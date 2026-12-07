#!/usr/bin/env python3
# Transform-coded Bad Apple!! video: variant data, Verilog generator and the
# integer reference renderer.
#
# The codec and every reference formula come from the transform study
# (~/pcbs/tinytapeout-ideation/transform-study, REPORT.md): a 2D shift-add DCT
# per frame (U horizontal x V vertical modes) plus a T-frame temporal
# Walsh-Hadamard transform, sparse 3-bit sign-magnitude coefficients, decoded at
# 64x48 (10x10 VGA pixels per cell) to a 0..12 grey ramp with a 2x2 Bayer dither.
# The functions below are stdlib ports of the study's numpy code:
#   int_basis_sa4 / int_basis_pow2 / rect_shifts / WHT4_INT
#   recon_rect_sa4 == recon_rect_int (integer hardware model, 8-bit clip)
#   render_field_vga
#
# usage:
#   gen_transform.py import <variant> [--study DIR]   coefficients from the study ROM -> tools/transform/<variant>.json
#   gen_transform.py gen <variant>                     src/video_core.v + src/video_rom.v, select variant
#   gen_transform.py check [variant]                   RTL arithmetic model == reference on every frame
#   gen_transform.py crosscheck [variant] --study DIR  stdlib reference == the study's numpy code (needs numpy)

import argparse
import bisect
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, 'tools', 'transform')
ACTIVE = os.path.join(DATA_DIR, 'active.json')
STUDY = os.path.expanduser('~/pcbs/tinytapeout-ideation/transform-study')

SONG_S = 219.07
TICK_HZ = 12000
FIELD_W = 64
FIELD_H = 48
CELL = 10

VARIANTS = {
    'S2': dict(study='S2_sa4_6x5_3D_N512_T4_f75', basis='sa4', frames=512, t_blk=4, u_modes=6, v_modes=5,
               r_rshift=2, ramp_shift=0, pad_k_bit=False,
               note='6x5 sa4 basis + 4-frame WHT, 512 frames (2.34 fps), >=75% floor'),
    'S6': dict(study='S6_sa4_6x5_3D_N384_T4_f75', basis='sa4', frames=384, t_blk=4, u_modes=6, v_modes=5,
               r_rshift=2, ramp_shift=0, pad_k_bit=False,
               note='6x5 sa4 basis + 4-frame WHT, 384 frames (1.75 fps), >=75% floor'),
    'L2b': dict(study='L2b_wf3d_N512_T4_6x4_f75', basis='pow2', frames=512, t_blk=4, u_modes=6, v_modes=4,
                r_rshift=1, ramp_shift=2, pad_k_bit=True,
                note='6x4 pow2 basis + 4-frame WHT, 512 frames (2.34 fps), >=75% floor'),
    'L2b_sched': dict(study='L2b_wf3d_N512_T4_6x4_f75', basis='pow2', frames=512, t_blk=4, u_modes=6, v_modes=4,
                      r_rshift=1, ramp_shift=2, pad_k_bit=True,
                      note='6x4 pow2 basis + 4-frame WHT, 512 frames, cut-aligned per-group schedule, >=75% floor'),
    'L2e': dict(study='L2e_wf3d_N256_T2_6x4_f80', basis='pow2', frames=256, t_blk=2, u_modes=6, v_modes=4,
                r_rshift=1, ramp_shift=2, pad_k_bit=True,
                note='6x4 pow2 basis + 2-frame WHT, 256 frames (1.17 fps), >=80% floor'),
}

WHT4_INT = [
    [1, 1, 1, 1],
    [1, 1, -1, -1],
    [1, -1, -1, 1],
    [1, -1, 1, -1],
]


def clog2(n):
    return max(1, math.ceil(math.log2(max(2, n))))


def int_basis_sa4(n_out, n_modes):
    b = []
    for y in range(n_out):
        row = []
        for m in range(n_modes):
            c = math.cos(math.pi * (2.0 * y + 1.0) * m / (2.0 * n_out))
            row.append(3 if m == 0 else int(round(c * 4.0)))
        b.append(row)
    return b


def int_basis_pow2(n_out, n_modes):
    cand = [-4, -2, -1, 0, 1, 2, 4]
    b = []
    for y in range(n_out):
        row = []
        for m in range(n_modes):
            c4 = math.cos(math.pi * (2.0 * y + 1.0) * m / (2.0 * n_out)) * 4.0
            d = [abs(c4 - v) for v in cand]
            row.append(2 if m == 0 else cand[d.index(min(d))])
        b.append(row)
    return b


def basis(cfg, n_out, n_modes):
    return int_basis_sa4(n_out, n_modes) if cfg['basis'] == 'sa4' else int_basis_pow2(n_out, n_modes)


def rect_shift(u, v):
    if u == 0 and v == 0:
        return 2
    return 1 if u + v <= 2 else 0


def wht_sign(t_blk, wt, tp):
    if t_blk == 4:
        return WHT4_INT[wt][tp]
    if t_blk == 2:
        return 1 if (wt == 0 or tp == 0) else -1
    return 1


def ticks_per_frame(cfg):
    return int(round(SONG_S * TICK_HZ / float(cfg['frames'])))


def frame_durations(cfg):
    sc = cfg.get('schedule')
    if not sc:
        return [ticks_per_frame(cfg)] * cfg['frames']
    if sc['mode'] != 'group':
        raise ValueError('unsupported schedule mode: %s' % sc['mode'])
    t = cfg['t_blk']
    step, low, base = sc['step_ticks'], sc['low_ticks'], sc['base_hi']
    deltas = sc['deltas']
    durs = []
    for c in sc['codes']:
        dur = (base + deltas[c]) * step + low
        durs.extend([dur] * t)
    return durs


def frame_ends(cfg):
    ends = cfg.get('_frame_ends')
    if ends is None:
        ends = []
        acc = 0
        for d in frame_durations(cfg):
            acc += d
            ends.append(acc)
        cfg['_frame_ends'] = ends
    return ends


def frame_span_ticks(cfg, fr):
    ends = frame_ends(cfg)
    t0 = 0 if fr == 0 else ends[fr - 1]
    return t0, ends[fr]


def frame_at_ticks(cfg, song_ticks):
    if 'schedule' not in cfg:
        return min(cfg['frames'] - 1, song_ticks // ticks_per_frame(cfg))
    return min(cfg['frames'] - 1, bisect.bisect_right(frame_ends(cfg), song_ticks))


def load_variant(name=None):
    if name is None:
        with open(ACTIVE) as f:
            name = json.load(f)['variant']
    with open(os.path.join(DATA_DIR, name + '.json')) as f:
        d = json.load(f)
    cfg = dict(VARIANTS[name])
    cfg['name'] = name
    t, um, vm = cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
    if 'schedule' in d:
        sc = d['schedule']
        if len(sc['codes']) != cfg['frames'] // t:
            raise ValueError('%s: expected %d schedule groups, got %d' % (name, cfg['frames'] // t, len(sc['codes'])))
        cfg['schedule'] = sc
        frame_ends(cfg)
    q = []
    for row in d['q']:
        q.append([[[row[(wt * um + u) * vm + v] for v in range(vm)] for u in range(um)] for wt in range(t)])
    if len(q) != cfg['frames'] // t:
        raise ValueError('%s: expected %d groups, got %d' % (name, cfg['frames'] // t, len(q)))
    return cfg, q


class Basis:
    def __init__(self, cfg):
        self.iy = basis(cfg, FIELD_H, cfg['v_modes'])
        self.ix = basis(cfg, FIELD_W, cfg['u_modes'])


def recon_frame(cfg, q, frame, bs=None):
    # recon_rect_int / recon_rect_sa4 for one frame: returns (field[48][64], r_q[48][U], r_yu[48][U])
    bs = bs or Basis(cfg)
    t, um, vm, rsh = cfg['t_blk'], cfg['u_modes'], cfg['v_modes'], cfg['r_rshift']
    g, tp = frame // t, frame % t
    qg = q[g]
    c_uv = [[sum(wht_sign(t, wt, tp) * (qg[wt][u][v] << rect_shift(u, v)) for wt in range(t))
             for v in range(vm)] for u in range(um)]
    r_yu = [[sum(c_uv[u][v] * bs.iy[y][v] for v in range(vm)) for u in range(um)] for y in range(FIELD_H)]
    r_q = [[min(127, max(-128, r >> rsh)) for r in row] for row in r_yu]
    field = [[sum(bs.ix[x][u] * rq[u] for u in range(um)) for x in range(FIELD_W)] for rq in r_q]
    return field, r_q, r_yu


def render_vga(cfg, field, hard=False, frame_odd=0):
    # render_field_vga: 480 rows of 640 grey bytes (0, 85, 170, 255)
    ramp = cfg['ramp_shift']
    rows = []
    for fy in range(FIELD_H):
        frow = field[fy]
        if hard:
            line = bytes(b for f in frow for b in [255 if f >= 0 else 0] * CELL)
            rows.extend([line] * CELL)
            continue
        lvl = [min(12, max(0, (f >> ramp) + 6)) for f in frow]
        pair = []
        for par in (0, 1):
            out = bytearray(640)
            for hx in range(640):
                b = (((hx & 1) ^ par ^ frame_odd) << 1) | (par ^ frame_odd)
                out[hx] = ((lvl[hx // CELL] + b) >> 2) * 85
            pair.append(bytes(out))
        for k in range(CELL):
            rows.append(pair[(fy * CELL + k) & 1])
    return rows


def render_vga_at_ticks(cfg, q, song_ticks, hard=False, frame_odd=0, bs=None):
    fr = frame_at_ticks(cfg, song_ticks)
    field, _, _ = recon_frame(cfg, q, fr, bs)
    return fr, render_vga(cfg, field, hard, frame_odd)


def sbits(lo, hi):
    # smallest two's complement width holding [lo, hi]
    n = 1
    while lo < -(1 << (n - 1)) or hi > (1 << (n - 1)) - 1:
        n += 1
    return n


def wrap(v, bits):
    m = 1 << bits
    v &= m - 1
    return v - m if v >= (m >> 1) else v


def rtl_widths(cfg, q):
    # Narrowest R register and accumulator that reproduce the reference on every frame of this ROM:
    # R must hold r_q unclipped (the reference clips at 8 bits but the data never gets there), the
    # accumulator works modulo 2^AW so it only has to hold R << r_rshift and the final field + 6.
    bs = Basis(cfg)
    r_lo = r_hi = f_lo = f_hi = 0
    for fr in range(cfg['frames']):
        field, r_q, r_yu = recon_frame(cfg, q, fr, bs)
        for row in r_yu:
            for r in row:
                if r >> cfg['r_rshift'] < -128 or r >> cfg['r_rshift'] > 127:
                    raise ValueError('R clips at 8 bits (frame %d); keep the clamp' % fr)
        r_lo = min(r_lo, min(min(r) for r in r_q))
        r_hi = max(r_hi, max(max(r) for r in r_q))
        f_lo = min(f_lo, min(min(f) for f in field))
        f_hi = max(f_hi, max(max(f) for f in field))
    rw = sbits(r_lo, r_hi)
    aw = max(rw + cfg['r_rshift'], sbits(f_lo, f_hi), sbits(0, (f_hi >> cfg['ramp_shift']) + 6))
    return dict(rw=rw, aw=aw, r_lo=r_lo, r_hi=r_hi, f_lo=f_lo, f_hi=f_hi)


def rtl_model_frame(cfg, q, frame, rw, aw, bs):
    # Bit-level model of the generated datapath: one shared AW-bit add/sub, R registers of RW bits,
    # basis LUTs folded at the half width (sign flip for odd modes) like the RTL
    t, um, vm, rsh = cfg['t_blk'], cfg['u_modes'], cfg['v_modes'], cfg['r_rshift']
    g, tp = frame // t, frame % t
    r = []
    for y in range(FIELD_H):
        ysym, yhi = (FIELD_H - 1 - y, 1) if y >= FIELD_H // 2 else (y, 0)
        ru = []
        for u in range(um):
            acc = 0
            for wt in range(t):
                for v in range(vm):
                    c = q[g][wt][u][v]
                    psi = bs.iy[ysym][v]
                    sgn = (c < 0) ^ (psi < 0) ^ (yhi & v & 1) ^ (wht_sign(t, wt, tp) < 0)
                    mag = (abs(c) * abs(psi)) << rect_shift(u, v)
                    acc = wrap(acc - mag if sgn else acc + mag, aw)
            ru.append(wrap(acc >> rsh, rw))
        r.append(ru)
    lvl = []
    for y in range(FIELD_H):
        row = []
        for x in range(FIELD_W):
            xsym, xhi = (FIELD_W - 1 - x, 1) if x >= FIELD_W // 2 else (x, 0)
            acc = 0
            for u in range(um):
                phi = bs.ix[xsym][u]
                sgn = (phi < 0) ^ (xhi & u & 1)
                mag = wrap(r[y][u] * abs(phi), aw)
                acc = wrap(acc - mag if sgn else acc + mag, aw)
            sc = wrap((acc >> cfg['ramp_shift']) + 6, aw)
            row.append(min(12, max(0, sc)))
        lvl.append(row)
    return lvl


def check_all(cfg, q, rw, aw):
    bs = Basis(cfg)
    bad = 0
    for fr in range(cfg['frames']):
        field, _, _ = recon_frame(cfg, q, fr, bs)
        ref = [[min(12, max(0, (f >> cfg['ramp_shift']) + 6)) for f in row] for row in field]
        if rtl_model_frame(cfg, q, fr, rw, aw, bs) != ref:
            bad += 1
    return bad


def import_study(name, study_dir):
    cfg = VARIANTS[name]
    path = os.path.join(study_dir, 'rtl', cfg['study'] + '_rom.v')
    txt = open(path).read()
    ab = int(re.search(r'input wire \[(\d+):0\] addr', txt).group(1)) + 1
    t, um, vm = cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
    ng = cfg['frames'] // t
    wb = {1: 0, 2: 1, 4: 2}[t]
    ub, vb = clog2(um), clog2(vm)
    kb = wb + ub + vb + (1 if cfg['pad_k_bit'] else 0)
    if clog2(ng) + kb != ab:
        raise ValueError('address width mismatch for %s' % path)
    q = [[0] * (t * um * vm) for _ in range(ng)]
    n = 0
    for m in re.finditer(r"\d+'d(\d+): data = 3'h([0-7]);", txt):
        a, d = int(m.group(1)), int(m.group(2), 16)
        g, k = a >> kb, a & ((1 << kb) - 1)
        v = k & ((1 << vb) - 1)
        u = (k >> vb) & ((1 << ub) - 1)
        wt = (k >> (vb + ub)) & ((1 << wb) - 1)
        if g >= ng or u >= um or v >= vm or (k >> (vb + ub + wb)):
            raise ValueError('stray ROM entry %d in %s' % (a, path))
        mag = d & 3
        q[g][(wt * um + u) * vm + v] = -mag if d & 4 else mag
        n += 1
    os.makedirs(DATA_DIR, exist_ok=True)
    out = os.path.join(DATA_DIR, name + '.json')
    head = {k: cfg[k] for k in ('basis', 'frames', 't_blk', 'u_modes', 'v_modes', 'r_rshift', 'ramp_shift', 'pad_k_bit')}
    with open(out, 'w') as f:
        f.write('{\n')
        f.write('  "variant": %s,\n' % json.dumps(name))
        f.write('  "source": %s,\n' % json.dumps('transform-study rtl/%s_rom.v' % cfg['study']))
        f.write('  "note": %s,\n' % json.dumps(cfg['note']))
        f.write('  "config": %s,\n' % json.dumps(head))
        f.write('  "layout": "q[group] = flattened [wt][u][v], signed -3..3",\n')
        f.write('  "q": [\n')
        f.write(',\n'.join('    ' + json.dumps(row, separators=(',', ':')) for row in q))
        f.write('\n  ]\n}\n')
    print('imported %s: %d groups, %d non-zero coefficients -> %s' % (name, ng, n, out))


def crosscheck(name, study_dir):
    sys.path.insert(0, os.path.join(study_dir, 'src'))
    import numpy as np
    from fixedpoint_encoders import int_basis_sa4 as np_sa4, WHT4_INT as np_wht
    from lean_rtl_and_verify import int_basis_pow2 as np_pow2, rect_shifts as np_shifts, recon_rect_int
    from test_lean_sa4_6x5 import recon_rect_sa4
    from test_64x48_and_visuals import render_field_vga
    cfg, q = load_variant(name)
    um, vm, t = cfg['u_modes'], cfg['v_modes'], cfg['t_blk']
    ok = np_wht.tolist() == WHT4_INT
    ok &= np_shifts(um, vm).tolist() == [[rect_shift(u, v) for u in range(um)] for v in range(vm)]
    for fn_np, fn in ((np_sa4, int_basis_sa4), (np_pow2, int_basis_pow2)):
        for n_out, nm in ((48, vm), (64, um), (24, vm), (32, um)):
            ok &= fn_np(n_out, nm).tolist() == fn(n_out, nm)
    print('basis/shift/WHT tables match:', ok)
    qa = np.array([[[[q[g][wt][u][v] for v in range(vm)] for u in range(um)] for wt in range(t)]
                   for g in range(len(q))], dtype=np.int32)
    np_basis = np_sa4 if cfg['basis'] == 'sa4' else np_pow2
    recon = recon_rect_sa4 if cfg['basis'] == 'sa4' else recon_rect_int
    fld, _ = recon(qa, t, um, vm, np_basis(48, vm), np_basis(64, um), cfg['r_rshift'])
    bs = Basis(cfg)
    bad = 0
    for fr in range(cfg['frames']):
        mine, _, _ = recon_frame(cfg, q, fr, bs)
        if np.array(mine).tolist() != fld[fr].tolist():
            bad += 1
    print('field mismatches vs study recon over %d frames: %d' % (cfg['frames'], bad))
    bad_px = 0
    for fr in (0, 101, 202, cfg['frames'] - 1):
        mine = render_vga(cfg, recon_frame(cfg, q, fr, bs)[0], False, fr & 1)
        ref = render_field_vga(fld[fr], cfg['ramp_shift'], fr & 1, False)
        bad_px += int((np.frombuffer(b''.join(mine), dtype=np.uint8).reshape(480, 640) != ref).sum())
        mine = render_vga(cfg, recon_frame(cfg, q, fr, bs)[0], True, 0)
        ref = render_field_vga(fld[fr], cfg['ramp_shift'], 0, True)
        bad_px += int((np.frombuffer(b''.join(mine), dtype=np.uint8).reshape(480, 640) != ref).sum())
    print('VGA pixel mismatches vs study render_field_vga (8 renders): %d' % bad_px)
    return ok and bad == 0 and bad_px == 0


def v_case(lines, sel, width, entries, out):
    lines.append('    case (%s)' % sel)
    for idx, assigns in entries:
        lines.append("      %d'd%d: begin %s end" % (width, idx, ' '.join('%s = %s;' % a for a in assigns)))
    lines.append('      default: ;')
    lines.append('    endcase')


def lut_entries(cfg, table, n_half, n_modes, sel_bits):
    ent = []
    for m in range(n_modes):
        for p in range(n_half):
            val = table[p][m]
            if val == 0:
                continue
            sgn = "1'b1" if val < 0 else "1'b0"
            if cfg['basis'] == 'sa4':
                ent.append(((m << 5) | p, [('SGN', sgn), ('MAG', "3'd%d" % abs(val))]))
            else:
                ent.append(((m << 5) | p, [('NZ', "1'b1"), ('SGN', sgn), ('SH', "2'd%d" % {1: 0, 2: 1, 4: 2}[abs(val)])]))
    return ent


def emit_core(path, cfg, w):
    n, t, um, vm = cfg['frames'], cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
    rsh, ramp, rw, aw = cfg['r_rshift'], cfg['ramp_shift'], w['rw'], w['aw']
    fb = clog2(n)
    wb = {1: 0, 2: 1, 4: 2}[t]
    vb = clog2(vm)
    tpf = ticks_per_frame(cfg)
    sc = cfg.get('schedule')
    durs = frame_durations(cfg)
    tb = clog2(max(durs))
    ng = n // t
    gb = clog2(ng)
    ab = gb + wb + 3 + vb + (1 if cfg['pad_k_bit'] else 0)
    sa4 = cfg['basis'] == 'sa4'
    bs = Basis(cfg)
    k_fields = (["1'b0"] if cfg['pad_k_bit'] else []) + (['hb_wt'] if t > 1 else []) + ['hb_u', 'hb_v']
    rom_grp = 'rom_kf' if t == 1 else 'rom_kf[%d:%d]' % (fb - 1, wb)
    last_wt = " && (hb_wt == %d'd%d)" % (wb, t - 1) if t > 1 else ''
    first_wt = " && (hb_wt == %d'd0)" % wb if t > 1 else ''
    if sc:
        tick_desc = '%d..%d ticks per frame, per-group schedule' % (min(durs), max(durs))
    else:
        tick_desc = '%d ticks per frame' % tpf

    L = []
    L += [
        '/*',
        ' * Copyright (c) 2026 cider',
        ' * SPDX-License-Identifier: Apache-2.0',
        ' *',
        ' * Generated by tools/gen_transform.py, variant %s: %s.' % (cfg['name'], cfg['note']),
        ' *',
        ' * Transform-coded racing-the-beam video decoder (no frame buffer, no multipliers):',
        ' * - frame index from the 12 kHz song enable (%s), latched in' % tick_desc,
        ' *   vertical blank so frames never tear; pause and song wrap follow the song.',
        ' * - each frame is a %dx%d-mode shift-add DCT (%s basis) of a %d-frame' % (um, vm, cfg['basis'], t),
        ' *   Walsh-Hadamard group: video_rom holds 3-bit sign-magnitude coefficients.',
        ' * - horizontal blank before each 64x48 cell row: R[u] = sum over (wt, v) of',
        ' *   c * psi_v(y) * wht(wt, t) << shift(u, v), %d clocks on one shared adder.' % (um * vm * t),
        ' * - active video: grey(x) = sum over u of R[u] * phi_u(x), one mode per clock,',
        ' *   6 clocks of every 10-pixel cell; 0..12 grey ramp to 2-bit with a 2x2 Bayer',
        ' *   dither inverted on odd frames (ui[1] = 0) or a hard threshold (ui[1] = 1).',
        ' * R is %d bits and the adder %d bits: the narrowest widths that are exact for' % (rw, aw),
        ' * this ROM on every frame (R spans %d..%d, the image sum %d..%d).' % (w['r_lo'], w['r_hi'], w['f_lo'], w['f_hi']),
        ' */',
        '',
        '`default_nettype none',
        '',
        'module video_core (',
        '    input  wire       clk,',
        '    input  wire       rst_n,',
        '    input  wire       song_en,',
        '    input  wire       song_wrap,',
        '    input  wire       hard_edges,',
        '    input  wire [9:0] hx,',
        '    input  wire [9:0] vy,',
        '    input  wire       hsync_in,',
        '    input  wire       vsync_in,',
        '    input  wire       active_in,',
        '    output reg  [1:0] px_out,',
        '    output reg        hsync_out,',
        '    output reg        vsync_out',
        ');',
        '',
        '  // Song-locked frame counter (frozen while paused) and the tear-free copy used by the ROM',
        '  reg [%d:0] kf_tick;' % (tb - 1),
        '  reg [%d:0] kf_song;' % (fb - 1),
        '  reg [%d:0] rom_kf;' % (fb - 1),
        '  reg       frame_odd;',
        '',
        '  // 64x48 cell counters: x_sub/y_sub count 0..9 inside a cell',
        '  reg [3:0] x_sub;',
        '  reg [5:0] ex;',
        '  reg [3:0] y_sub;',
        '  reg [5:0] ey;',
        '',
        '  // Per-row horizontal weights, shared accumulator and grey level pipeline',
    ]
    for u in range(um):
        L.append('  reg signed [%d:0] r_%d;' % (rw - 1, u))
    L += [
        '  reg signed [%d:0] acc;' % (aw - 1),
        '  reg [3:0] px_lvl;',
        '  reg [3:0] px_lvl_next;',
        '',
        '  // Horizontal-blank sequencer over (u, wt, v)',
        '  reg       hb_run;',
        '  reg [2:0] hb_u;',
        '  reg [%d:0] hb_v;' % (vb - 1),
    ]
    if t > 1:
        L.append('  reg [%d:0] hb_wt;' % (wb - 1))
        L.append('  wire [%d:0] rom_tp = rom_kf[%d:0];' % (wb - 1, wb - 1))
    if sc:
        step, low, base_hi = sc['step_ticks'], sc['low_ticks'], sc['base_hi']
        deltas, codes = sc['deltas'], sc['codes']
        lo_b = int(round(math.log2(step)))
        if (1 << lo_b) != step or not (1 <= low <= step):
            raise ValueError('schedule step_ticks must be power of 2 and 1 <= low_ticks <= step_ticks')
        hi_b = tb - lo_b
        cb = clog2(len(deltas))
        kf_grp = 'kf_song' if t == 1 else 'kf_song[%d:%d]' % (fb - 1, wb)
        L += [
            '',
            '  // Per-group variable frame duration: %d-bit code -> upper %d bits of kf_tick (%d-tick step)' % (cb, hi_b, step),
            '  reg [%d:0] dur_code;' % (cb - 1),
            '  always @(*) begin',
            "    dur_code = %d'd0;" % cb,
            '    case (%s)' % kf_grp,
        ]
        for gi, code in enumerate(codes):
            if code != 0:
                L.append("      %d'd%d: dur_code = %d'd%d;" % (gb, gi, cb, code))
        L += [
            '      default: ;',
            '    endcase',
            '  end',
            '',
            '  reg [%d:0] dur_hi;' % (hi_b - 1),
            '  always @(*) begin',
            '    case (dur_code)',
        ]
        for ci, d in enumerate(deltas):
            L.append("      %d'd%d: dur_hi = %d'd%d;" % (cb, ci, hi_b, base_hi + d))
        L += [
            "      default: dur_hi = %d'd%d;" % (hi_b, base_hi),
            '    endcase',
            '  end',
            "  wire kf_last_tick = (kf_tick[%d:0] == %d'd%d) && (kf_tick[%d:%d] == dur_hi);" % (
                lo_b - 1, lo_b, low - 1, tb - 1, lo_b),
        ]
    L += [
        '',
        '  wire [%d:0] rom_addr = {%s, %s};' % (ab - 1, rom_grp, ', '.join(k_fields)),
        '  wire [2:0] rom_data;',
        '',
        '  video_rom rom_i (',
        '      .addr(rom_addr),',
        '      .data(rom_data)',
        '  );',
        '',
        '  wire       c_sgn = rom_data[2];',
        '  wire [1:0] c_mag = rom_data[1:0];',
        '',
        '  // Vertical basis psi_v(y), folded at y = 24 (odd modes flip sign)',
        "  wire [3:0] uv_sum = {1'b0, hb_u} + {%d'd0, hb_v};" % (4 - vb),
        "  wire [1:0] uv_sh  = (uv_sum == 4'd0) ? 2'd2 : ((uv_sum <= 4'd2) ? 2'd1 : 2'd0);",
        "  wire [5:0] ey_hb  = (vy == 10'd523) ? 6'd0 : (ey + 6'd1);",
        "  wire       ey_hi  = (ey_hb >= 6'd24);",
        "  wire [4:0] ey_mir = 5'd15 - ey_hb[4:0];",
        "  wire [4:0] ey_sym = ey_hi ? ey_mir : ey_hb[4:0];",
        '',
    ]
    if sa4:
        L += ['  reg       psi_sgn_raw;', '  reg [2:0] psi_mag;', '', '  always @(*) begin',
              "    psi_sgn_raw = 1'b0;", "    psi_mag     = 3'd0;"]
        ent = [(i, [(k.replace('SGN', 'psi_sgn_raw').replace('MAG', 'psi_mag'), v) for k, v in a])
               for i, a in lut_entries(cfg, bs.iy, 24, vm, vb + 5)]
    else:
        L += ['  reg       psi_nz;', '  reg       psi_sgn_raw;', '  reg [1:0] psi_sh;', '', '  always @(*) begin',
              "    psi_nz      = 1'b0;", "    psi_sgn_raw = 1'b0;", "    psi_sh      = 2'd0;"]
        ent = [(i, [(k.replace('NZ', 'psi_nz').replace('SGN', 'psi_sgn_raw').replace('SH', 'psi_sh'), v) for k, v in a])
               for i, a in lut_entries(cfg, bs.iy, 24, vm, vb + 5)]
    v_case(L, '{hb_v, ey_sym}', vb + 5, ent, None)
    L += ['  end', '', '  wire psi_sgn = psi_sgn_raw ^ (ey_hi & hb_v[0]);', '']
    if t == 4:
        L += ['  // Temporal WHT sign of mode wt at frame rom_tp within the group',
              "  wire wt_flip = (hb_wt == 2'd1) ? rom_tp[1] :",
              "                 (hb_wt == 2'd2) ? (rom_tp[1] ^ rom_tp[0]) :",
              "                 (hb_wt == 2'd3) ? rom_tp[0] : 1'b0;"]
    elif t == 2:
        L += ['  wire wt_flip = hb_wt & rom_tp[0];']
    else:
        L += ["  wire wt_flip = 1'b0;"]
    if sa4:
        L += [
            "  wire [3:0] vp_mag  = (c_mag == 2'd1) ? {1'b0, psi_mag} :",
            "                       (c_mag == 2'd2) ? {psi_mag, 1'b0} :",
            "                       (c_mag == 2'd3) ? ({1'b0, psi_mag} + {psi_mag, 1'b0}) : 4'd0;",
            "  wire [6:0] v_mag_u = {3'd0, vp_mag} << uv_sh;",
        ]
    else:
        L += [
            "  wire [2:0] v_tot_sh = {1'b0, uv_sh} + {1'b0, psi_sh};",
            "  wire [6:0] v_mag_u  = psi_nz ? ({5'd0, c_mag} << v_tot_sh) : 7'd0;",
        ]
    L += [
        '  wire       v_sgn   = c_sgn ^ psi_sgn ^ wt_flip;',
        '',
        '  // Horizontal basis phi_u(x) for the next cell, folded at x = 32; cell 0 is',
        '  // evaluated in the last 16 clocks of the previous line (hx 784..793)',
        "  wire       pre_x0  = (hx >= 10'd784) && (hx < 10'd794);",
        '  wire [3:0] h_step  = pre_x0 ? hx[3:0] : x_sub;',
        "  wire [5:0] ex_eval = pre_x0 ? 6'd0 : (ex + 6'd1);",
        '  wire       ex_hi   = ex_eval[5];',
        "  wire [4:0] ex_sym  = ex_hi ? ~ex_eval[4:0] : ex_eval[4:0];",
        '  wire [2:0] u_cur   = h_step[2:0];',
        '',
        '  reg signed [%d:0] r_sel;' % (rw - 1),
        '',
        '  always @(*) begin',
        '    case (u_cur)',
    ]
    for u in range(um):
        L.append("      3'd%d:    r_sel = r_%d;" % (u, u))
    L += ["      default: r_sel = %d'sd0;" % rw, '    endcase', '  end', '']
    if sa4:
        L += ['  reg       phi_sgn_raw;', '  reg [2:0] phi_mag;', '', '  always @(*) begin',
              "    phi_sgn_raw = 1'b0;", "    phi_mag     = 3'd0;"]
        ent = [(i, [(k.replace('SGN', 'phi_sgn_raw').replace('MAG', 'phi_mag'), v) for k, v in a])
               for i, a in lut_entries(cfg, bs.ix, 32, um, 8)]
    else:
        L += ['  reg       phi_nz;', '  reg       phi_sgn_raw;', '  reg [1:0] phi_sh;', '', '  always @(*) begin',
              "    phi_nz      = 1'b0;", "    phi_sgn_raw = 1'b0;", "    phi_sh      = 2'd0;"]
        ent = [(i, [(k.replace('NZ', 'phi_nz').replace('SGN', 'phi_sgn_raw').replace('SH', 'phi_sh'), v) for k, v in a])
               for i, a in lut_entries(cfg, bs.ix, 32, um, 8)]
    v_case(L, '{u_cur, ex_sym}', 8, ent, None)
    L += ['  end', '', '  wire phi_sgn = phi_sgn_raw ^ (ex_hi & u_cur[0]);', '']
    ext = aw - rw
    pad = ' ' * len('signed [%d:0]' % (aw - 1))
    L.append('  wire signed [%d:0] r_ext   = {{%d{r_sel[%d]}}, r_sel};' % (aw - 1, ext, rw - 1))
    if sa4:
        L += [
            '  wire signed [%d:0] r_x3    = r_ext + (r_ext <<< 1);' % (aw - 1),
            "  wire signed [%d:0] h_mag_s = (phi_mag == 3'd1) ? r_ext :" % (aw - 1),
            "                              (phi_mag == 3'd2) ? (r_ext <<< 1) :",
            "                              (phi_mag == 3'd3) ? r_x3 :",
            "                              (phi_mag == 3'd4) ? (r_ext <<< 2) : %d'sd0;" % aw,
        ]
    else:
        L.append("  wire signed [%d:0] h_mag_s = phi_nz ? (r_ext <<< phi_sh) : %d'sd0;" % (aw - 1, aw))
    if aw >= 8:
        vmag = "$signed({%d'd0, v_mag_u})" % (aw - 7) if aw > 7 else '$signed(v_mag_u)'
    else:
        vmag = '$signed(v_mag_u[%d:0])' % (aw - 1)
    L += [
        '  wire signed [%d:0] v_mag_s = %s;' % (aw - 1, vmag),
        '',
        '  // One shared add/sub: vertical sums during hb_run, horizontal sums otherwise',
        '  wire %s op_sub   = hb_run ? v_sgn : phi_sgn;' % pad,
        '  wire signed [%d:0] op_b     = hb_run ? v_mag_s : h_mag_s;' % (aw - 1),
        "  wire %s acc_clr  = hb_run ? ((hb_v == %d'd0)%s) : (h_step == 4'd0);" % (pad, vb, first_wt),
        "  wire signed [%d:0] op_a     = acc_clr ? %d'sd0 : acc;" % (aw - 1, aw),
        '  wire signed [%d:0] acc_next = op_sub ? (op_a - op_b) : (op_a + op_b);' % (aw - 1),
        '  wire signed [%d:0] r_new    = acc_next[%d:%d];' % (rw - 1, rw + rsh - 1, rsh),
        "  wire signed [%d:0] acc_sc   = (acc >>> %d) + %d'sd6;" % (aw - 1, ramp, aw),
        "  wire %s lvl_clip = (acc_sc < %d'sd0) ? 4'd0 : ((acc_sc > %d'sd12) ? 4'd12 : acc_sc[3:0]);" % ('[3:0]'.ljust(len(pad)), aw, aw),
        '',
        '  // 2x2 Bayer dither, inverted on odd frames; hard mode thresholds at zero',
        '  wire [1:0] bayer_t = {hx[0] ^ vy[0] ^ frame_odd, vy[0] ^ frame_odd};',
        "  wire [3:0] dith_s  = px_lvl + {2'b00, bayer_t};",
        "  wire [1:0] hard_2b = (px_lvl >= 4'd6) ? 2'b11 : 2'b00;",
        "  wire [1:0] vis_px  = active_in ? (hard_edges ? hard_2b : dith_s[3:2]) : 2'b00;",
        '  wire       _unused = &{1\'b0, dith_s[1:0]};',
        '',
        '  always @(posedge clk) begin',
        '    if (!rst_n) begin',
        "      kf_tick     <= %d'd0;" % tb,
        "      kf_song     <= %d'd0;" % fb,
        "      rom_kf      <= %d'd0;" % fb,
        "      frame_odd   <= 1'b0;",
        "      x_sub       <= 4'd0;",
        "      ex          <= 6'd0;",
        "      y_sub       <= 4'd0;",
        "      ey          <= 6'd0;",
    ]
    for u in range(um):
        L.append("      r_%d         <= %d'sd0;" % (u, rw))
    L += [
        "      acc         <= %d'sd0;" % aw,
        "      px_lvl      <= 4'd0;",
        "      px_lvl_next <= 4'd0;",
        "      hb_run      <= 1'b0;",
        "      hb_u        <= 3'd0;",
        "      hb_v        <= %d'd0;" % vb,
    ]
    if t > 1:
        L.append("      hb_wt       <= %d'd0;" % wb)
    L += [
        "      px_out      <= 2'b00;",
        "      hsync_out   <= 1'b1;",
        "      vsync_out   <= 1'b1;",
        '    end else begin',
        '      // 1. Song-locked frame index (holds the last frame until the song wraps)',
        '      if (song_wrap) begin',
        "        kf_tick <= %d'd0;" % tb,
        "        kf_song <= %d'd0;" % fb,
        '      end else if (song_en) begin',
        '        if (%s) begin' % ('kf_last_tick' if sc else ("kf_tick == %d'd%d" % (tb, tpf - 1))),
        "          kf_tick <= %d'd0;" % tb,
        "          if (kf_song != %d'd%d) kf_song <= kf_song + %d'd1;" % (fb, n - 1, fb),
        '        end else begin',
        "          kf_tick <= kf_tick + %d'd1;" % tb,
        '        end',
        '      end',
        '',
        '      // 2. Latch the frame and flip the dither phase in vertical blank',
        "      if ((vy == 10'd522) && (hx == 10'd0)) begin",
        '        rom_kf    <= kf_song;',
        '        frame_odd <= ~frame_odd;',
        '      end',
        '',
        '      // 3. Cell counters',
        "      if (hx == 10'd799) begin",
        "        x_sub <= 4'd0;",
        "        ex    <= 6'd0;",
        "        if (vy == 10'd524) begin",
        "          y_sub <= 4'd0;",
        "          ey    <= 6'd0;",
        "        end else if (vy < 10'd480) begin",
        "          if (y_sub == 4'd9) begin",
        "            y_sub <= 4'd0;",
        "            ey    <= ey + 6'd1;",
        '          end else begin',
        "            y_sub <= y_sub + 4'd1;",
        '          end',
        '        end',
        '      end else if (active_in) begin',
        "        if (x_sub == 4'd9) begin",
        "          x_sub <= 4'd0;",
        "          ex    <= ex + 6'd1;",
        '        end else begin',
        "          x_sub <= x_sub + 4'd1;",
        '        end',
        '      end',
        '',
        '      // 4. Vertical sums for the next cell row in horizontal blank, then the',
        '      //    horizontal sum of the next cell during the current one',
        "      if ((hx == 10'd650) && ((vy == 10'd523) || ((vy < 10'd479) && (y_sub == 4'd9)))) begin",
        "        hb_run <= 1'b1;",
        "        hb_u   <= 3'd0;",
        "        hb_v   <= %d'd0;" % vb,
    ]
    if t > 1:
        L.append("        hb_wt  <= %d'd0;" % wb)
    L += [
        '      end else if (hb_run) begin',
        '        acc <= acc_next;',
        "        if ((hb_v == %d'd%d)%s) begin" % (vb, vm - 1, last_wt),
        '          case (hb_u)',
    ]
    for u in range(um):
        L.append("            3'd%d:    r_%d <= r_new;" % (u, u))
    L += [
        '            default: ;',
        '          endcase',
        "          hb_v <= %d'd0;" % vb,
    ]
    if t > 1:
        L.append("          hb_wt <= %d'd0;" % wb)
    L += [
        "          if (hb_u == 3'd%d) hb_run <= 1'b0;" % (um - 1),
        "          else hb_u <= hb_u + 3'd1;",
    ]
    if t > 1:
        L += [
            "        end else if (hb_v == %d'd%d) begin" % (vb, vm - 1),
            "          hb_v  <= %d'd0;" % vb,
            "          hb_wt <= hb_wt + %d'd1;" % wb,
        ]
    L += [
        '        end else begin',
        "          hb_v <= hb_v + %d'd1;" % vb,
        '        end',
        '      end else if (pre_x0 || active_in) begin',
        "        if (h_step < 4'd%d) begin" % um,
        '          acc <= acc_next;',
        "        end else if (h_step == 4'd%d) begin" % um,
        '          px_lvl_next <= lvl_clip;',
        '        end',
        '      end',
        "      if ((hx == 10'd799) || (active_in && (x_sub == 4'd9))) begin",
        '        px_lvl <= px_lvl_next;',
        '      end',
        '',
        '      // 5. Registered VGA outputs (1-cycle aligned with sync)',
        '      px_out    <= vis_px;',
        '      hsync_out <= hsync_in;',
        '      vsync_out <= vsync_in;',
        '    end',
        '  end',
        '',
        'endmodule',
        '',
        '`default_nettype wire',
    ]
    with open(path, 'w') as f:
        f.write('\n'.join(L) + '\n')


def emit_rom(path, cfg, q):
    t, um, vm = cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
    wb = {1: 0, 2: 1, 4: 2}[t]
    ub, vb = 3, clog2(vm)
    kb = wb + ub + vb + (1 if cfg['pad_k_bit'] else 0)
    ab = clog2(len(q)) + kb
    L = [
        '/*',
        ' * Copyright (c) 2026 cider',
        ' * SPDX-License-Identifier: Apache-2.0',
        ' *',
        ' * Generated by tools/gen_transform.py, variant %s: %s.' % (cfg['name'], cfg['note']),
        ' * Address {group, %swt, u, v}; data {sign, magnitude[1:0]} (sign is 0 when the',
        ' * magnitude is 0). Only non-zero coefficients are listed so the table stays sparse.',
        ' */',
        '',
        '`default_nettype none',
        '',
        'module video_rom (',
        '    input  wire [%d:0] addr,' % (ab - 1),
        '    output reg  [2:0]  data',
        ');',
        '',
        '  always @(*) begin',
        '    case (addr)',
    ]
    L[5] = L[5] % ('0, ' if cfg['pad_k_bit'] else '')
    n = 0
    for g, qg in enumerate(q):
        for wt in range(t):
            for u in range(um):
                for v in range(vm):
                    c = qg[wt][u][v]
                    if c == 0:
                        continue
                    a = (g << kb) | (wt << (ub + vb)) | (u << vb) | v
                    L.append("      %d'd%d: data = 3'h%x;" % (ab, a, (4 if c < 0 else 0) | abs(c)))
                    n += 1
    L += [
        "      default: data = 3'd0;",
        '    endcase',
        '  end',
        '',
        'endmodule',
        '',
        '`default_nettype wire',
    ]
    with open(path, 'w') as f:
        f.write('\n'.join(L) + '\n')
    return n


def main(argv=None):
    p = argparse.ArgumentParser(description='Transform-coded video ROM/decoder generator and reference.')
    p.add_argument('cmd', choices=['import', 'gen', 'check', 'crosscheck'])
    p.add_argument('variant', nargs='?', choices=sorted(VARIANTS))
    p.add_argument('--study', default=STUDY)
    a = p.parse_args(argv)
    if a.cmd == 'import':
        import_study(a.variant, a.study)
        return 0
    if a.cmd == 'crosscheck':
        return 0 if crosscheck(a.variant, a.study) else 1
    cfg, q = load_variant(a.variant)
    w = rtl_widths(cfg, q)
    if a.cmd == 'check':
        bad = check_all(cfg, q, w['rw'], w['aw'])
        print('RTL_MODEL_CHECK %s: frames=%d R=%d bits acc=%d bits mismatching_frames=%d -> %s' % (
            cfg['name'], cfg['frames'], w['rw'], w['aw'], bad, 'PASS' if bad == 0 else 'FAIL'))
        return 0 if bad == 0 else 1
    n = emit_rom(os.path.join(ROOT, 'src', 'video_rom.v'), cfg, q)
    emit_core(os.path.join(ROOT, 'src', 'video_core.v'), cfg, w)
    with open(ACTIVE, 'w') as f:
        json.dump({'variant': cfg['name']}, f)
        f.write('\n')
    durs = frame_durations(cfg)
    tpf_s = '%d..%d' % (min(durs), max(durs)) if 'schedule' in cfg else '%d' % ticks_per_frame(cfg)
    print('generated %s: %d frames, %d non-zero coefficients, R %d bits (%d..%d), acc %d bits (field %d..%d), %s ticks/frame' % (
        cfg['name'], cfg['frames'], n, w['rw'], w['r_lo'], w['r_hi'], w['aw'], w['f_lo'], w['f_hi'], tpf_s))
    return 0


if __name__ == '__main__':
    sys.exit(main())
