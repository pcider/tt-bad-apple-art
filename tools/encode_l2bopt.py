#!/usr/bin/env python3
import argparse
import json
import math
import os
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_transform as gt
import eval_video as ev

OPT_BIN = os.path.join(ROOT, '.scratch', 'tmp', 'opt_enc')
OPT_SRC = os.path.join(ROOT, '.scratch', 'opt_enc.cpp')


def mat_inv(a):
    n = len(a)
    m = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        d = m[col][col]
        for j in range(2 * n):
            m[col][j] /= d
        for r in range(n):
            if r != col:
                f = m[r][col]
                for j in range(2 * n):
                    m[r][j] -= f * m[col][j]
    return [row[n:] for row in m]


def pinv(b):
    h, m = len(b), len(b[0])
    g = [[sum(b[y][i] * b[y][j] for y in range(h)) for j in range(m)] for i in range(m)]
    gi = mat_inv(g)
    return [[sum(gi[i][k] * b[y][k] for k in range(m)) for y in range(h)] for i in range(m)]


def build_weights_and_targets(raw, n_src, cfg, moment_weights=None):
    tpf = gt.ticks_per_frame(cfg)
    src_fps = n_src / gt.SONG_S
    n_fr = cfg['frames']
    moments = [[] for _ in range(n_fr)]
    for k in range(ev.N_MOMENTS):
        t = k / 30.0
        s_idx = min(n_src - 1, int(t * src_fps))
        fr = min(n_fr - 1, int(t * ev.TICK_HZ_HW) // tpf)
        mw = 1 if moment_weights is None else moment_weights[k]
        moments[fr].append((s_idx, mw))

    # Build W80[fr][4800] signed int weights and total weight per frame
    w80 = []
    tot_w = []
    for fr in range(n_fr):
        acc = [0] * 4800
        tw = 0
        for s_idx, mw in moments[fr]:
            tw += mw
            off = s_idx * 600
            p = 0
            for bi in range(600):
                byte = raw[off + bi]
                for sh in (7, 6, 5, 4, 3, 2, 1, 0):
                    acc[p] += mw if ((byte >> sh) & 1) else -mw
                    p += 1
        w80.append(acc)
        tot_w.append(max(1, tw))
    return w80, tot_w


def make_starts(cfg, q_l2b, w80, tot_w, bs):
    xmap, ymap = ev.axis_map(80), ev.axis_map(60)
    # Build reverse area map from 80x60 -> 64x48
    py = pinv(bs.iy)
    px = pinv(bs.ix)
    um, vm, t_blk = cfg['u_modes'], cfg['v_modes'], cfg['t_blk']
    n_grp = cfg['frames'] // t_blk
    sh_tbl = [[gt.rect_shift(u, v) for v in range(vm)] for u in range(um)]

    # Project each frame's weighted consensus W80 to 64x48 normalized in [-1, 1]
    c_sp = []
    for fr in range(cfg['frames']):
        w_fr = w80[fr]
        num = [[0.0] * 64 for _ in range(48)]
        den = [[0.0] * 64 for _ in range(48)]
        for y8 in range(60):
            yp = ymap[y8]
            row_off = y8 * 80
            for x8 in range(80):
                val = w_fr[row_off + x8]
                xp = xmap[x8]
                for yi, yw in yp:
                    nrow = num[yi]
                    drow = den[yi]
                    for xi, xw in xp:
                        wt = yw * xw
                        nrow[xi] += wt * val
                        drow[xi] += wt
        tw = float(tot_w[fr])
        t64 = [[num[y][x] / (den[y][x] * tw) for x in range(64)] for y in range(48)]
        # tmp[v][x] = sum_y py[v][y] * t64[y][x]
        tmp = [[sum(py[v][y] * t64[y][x] for y in range(48)) for x in range(64)] for v in range(vm)]
        c_uv = [[sum(tmp[v][x] * px[u][x] for x in range(64)) for v in range(vm)] for u in range(um)]
        c_sp.append(c_uv)

    starts = []
    scale_mults = (0.45, 0.70, 0.95, 1.25, 1.65, 2.20)
    for g in range(n_grp):
        g_starts = []
        # 0: original L2b
        flat_l2b = [q_l2b[g][wt][u][v] for wt in range(t_blk) for u in range(um) for v in range(vm)]
        g_starts.append(flat_l2b)
        # 1: zeros
        g_starts.append([0] * (t_blk * um * vm))
        # WHT4 of c_sp
        c3d = [[[0.0] * vm for _ in range(um)] for _ in range(t_blk)]
        mx = 1e-6
        for wt in range(t_blk):
            for u in range(um):
                for v in range(vm):
                    s = 0.25 * sum(gt.WHT4_INT[wt][tp] * c_sp[4 * g + tp][u][v] for tp in range(t_blk))
                    c3d[wt][u][v] = s
                    r = abs(s) / (1 << sh_tbl[u][v])
                    if r > mx:
                        mx = r
        s0 = mx / 3.0
        for mult in scale_mults:
            sc = s0 * mult
            row = []
            for wt in range(t_blk):
                for u in range(um):
                    for v in range(vm):
                        norm = c3d[wt][u][v] / (sc * (1 << sh_tbl[u][v]))
                        mag = int(math.floor(abs(norm) + 0.65))
                        if mag > 3:
                            mag = 3
                        row.append(-mag if norm < 0 else mag)
            g_starts.append(row)
        starts.append(g_starts)
    return starts


def solve_mckp(group_sols, nz_cap):
    # Exact 1D DP: dp[g][b] = max total score using <= b non-zeros in groups 0..g-1
    n_grp = len(group_sols)
    neg_inf = -(1 << 60)
    dp = [neg_inf] * (nz_cap + 1)
    dp[0] = 0
    choice = []
    for g in range(n_grp):
        sols = group_sols[g]
        ndp = [neg_inf] * (nz_cap + 1)
        ch = [-1] * (nz_cap + 1)
        for idx, (nz, sc, _) in enumerate(sols):
            if nz > nz_cap:
                continue
            for b in range(nz, nz_cap + 1):
                prev = dp[b - nz]
                if prev == neg_inf:
                    continue
                cand = prev + sc
                if cand > ndp[b]:
                    ndp[b] = cand
                    ch[b] = idx
        dp = ndp
        choice.append(ch)
    best_b = max(range(nz_cap + 1), key=lambda b: dp[b])
    picked = [None] * n_grp
    b = best_b
    for g in range(n_grp - 1, -1, -1):
        idx = choice[g][b]
        nz, sc, q_flat = group_sols[g][idx]
        picked[g] = q_flat
        b -= nz
    return picked, best_b, dp[best_b]


def flat_to_q(cfg, rows):
    t, um, vm = cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
    return [[[[row[(wt * um + u) * vm + v] for v in range(vm)]
              for u in range(um)] for wt in range(t)] for row in rows]


def save_variant_json(path, name, cfg, rows, note):
    head = {k: cfg[k] for k in ('basis', 'frames', 't_blk', 'u_modes', 'v_modes', 'r_rshift', 'ramp_shift', 'pad_k_bit')}
    with open(path, 'w') as f:
        f.write('{\n')
        f.write('  "variant": %s,\n' % json.dumps(name))
        f.write('  "source": "tools/encode_l2bopt.py (consensus + exact-hw coord descent)",\n')
        f.write('  "note": %s,\n' % json.dumps(note))
        f.write('  "config": %s,\n' % json.dumps(head))
        f.write('  "layout": "q[group] = flattened [wt][u][v], signed -3..3",\n')
        f.write('  "q": [\n')
        f.write(',\n'.join('    ' + json.dumps(list(row), separators=(',', ':')) for row in rows))
        f.write('\n  ]\n}\n')


def run_opt(cfg, q_l2b, raw, n_src, lams, soft_tie=1, threads=8, moment_weights=None):
    bs = gt.Basis(cfg)
    w80, tot_w = build_weights_and_targets(raw, n_src, cfg, moment_weights)
    starts = make_starts(cfg, q_l2b, w80, tot_w, bs)
    n_starts = len(starts[0])

    in_path = os.path.join(ROOT, '.scratch', 'tmp', 'opt_in.bin')
    out_path = os.path.join(ROOT, '.scratch', 'tmp', 'opt_out.bin')
    with open(in_path, 'wb') as f:
        for row in bs.iy:
            f.write(struct.pack('<4i', *row))
        for row in bs.ix:
            f.write(struct.pack('<6i', *row))
        f.write(struct.pack('<2i', n_starts, len(lams)))
        f.write(struct.pack('<%di' % len(lams), *lams))
        for fr in range(cfg['frames']):
            f.write(struct.pack('<4800i', *w80[fr]))
        for g_starts in starts:
            for s in g_starts:
                f.write(struct.pack('<96b', *s))

    t0 = time.time()
    subprocess.run([OPT_BIN, in_path, out_path, str(soft_tie), str(threads)], check=True)
    dt = time.time() - t0

    group_sols = []
    with open(out_path, 'rb') as f:
        for _ in range(cfg['frames'] // cfg['t_blk']):
            (cnt,) = struct.unpack('<i', f.read(4))
            sols = []
            for _ in range(cnt):
                nz, sc = struct.unpack('<iq', f.read(12))
                q_flat = list(struct.unpack('<96b', f.read(96)))
                sols.append((nz, sc, q_flat))
            group_sols.append(sols)
    return group_sols, dt


def main():
    p = argparse.ArgumentParser(description='Encode optimized L2b variant with exact-hardware search.')
    p.add_argument('--out', default=os.path.join(ROOT, '.scratch', 'tmp', 'L2bopt.json'))
    p.add_argument('--name', default='L2bopt')
    p.add_argument('--base', default='L2b', help='Starting variant (L2b, L2i, ...)')
    p.add_argument('--nz-cap', type=int, default=1332)
    p.add_argument('--soft-tie', type=int, default=1)
    p.add_argument('--threads', type=int, default=8)
    p.add_argument('--reweight', type=float, default=0.0, help='Extra weight for hard-but-solvable moments')
    a = p.parse_args()

    cfg, q_l2b = gt.load_variant(a.base)
    raw, n_src, src_ints = ev.load_source()
    lams = [0, 50, 120, 220, 380, 650, 1100, 1900, 3200]

    group_sols, dt = run_opt(cfg, q_l2b, raw, n_src, lams, a.soft_tie, a.threads)
    print('pass 1 C++ search done in %.2fs' % dt)

    if a.reweight > 0.0:
        picked0, _, _ = solve_mckp(group_sols, a.nz_cap)
        q0 = flat_to_q(cfg, picked0)
        hard0, _ = ev.build_chip_bits(cfg, q0)
        tpf = gt.ticks_per_frame(cfg)
        src_fps = n_src / gt.SONG_S
        # Compute per-frame oracle consensus to distinguish codec error from scene cuts
        w80_u, _ = build_weights_and_targets(raw, n_src, cfg, None)
        oracle_bits = []
        for fr in range(cfg['frames']):
            v = 0
            for val in w80_u[fr]:
                v = (v << 1) | (1 if val >= 0 else 0)
            oracle_bits.append(v)
        m_weights = []
        boosted = 0
        for k in range(ev.N_MOMENTS):
            t = k / 30.0
            s_idx = min(n_src - 1, int(t * src_fps))
            fr = min(cfg['frames'] - 1, int(t * ev.TICK_HZ_HW) // tpf)
            acc = (4800 - (src_ints[s_idx] ^ hard0[fr]).bit_count()) / 48.0
            ora = (4800 - (src_ints[s_idx] ^ oracle_bits[fr]).bit_count()) / 48.0
            if acc < 82.0 and (ora - acc) >= 5.0:
                w = int(round(10 * (1.0 + a.reweight * min(1.0, (82.0 - acc) / 12.0))))
                boosted += 1
            else:
                w = 10
            m_weights.append(w)
        print('reweighting %d hard-but-solvable moments (factor %.2f)' % (boosted, a.reweight))
        lams_rw = [x * 10 for x in lams]
        group_sols, dt2 = run_opt(cfg, q0, raw, n_src, lams_rw, a.soft_tie, a.threads, m_weights)
        print('pass 2 C++ search done in %.2fs' % dt2)

    for cap in sorted(set([1100, 1200, 1280, a.nz_cap])):
        if cap > a.nz_cap:
            continue
        picked, used_nz, _ = solve_mckp(group_sols, cap)
        q_opt = flat_to_q(cfg, picked)
        r = ev.evaluate(cfg, q_opt, src_ints)
        w = r['widths']
        print('cap=%4d used=%4d R=%db acc=%db | full hard %5.2f%% (p10 %5.2f%% w %5.2f%%) soft %5.2f%% | 55-80s hard %5.2f%% (p10 %5.2f%% w %5.2f%%) soft %5.2f%% (p10 %5.2f%%)' % (
            cap, used_nz, w['rw'], w['aw'],
            r['hard']['all']['mean'], r['hard']['all']['p10'], r['hard']['all']['worst'], r['soft']['all']['mean'],
            r['hard']['win']['mean'], r['hard']['win']['p10'], r['hard']['win']['worst'],
            r['soft']['win']['mean'], r['soft']['win']['p10']))

    picked, used_nz, _ = solve_mckp(group_sols, a.nz_cap)
    note = '6x4 pow2 basis + 4-frame WHT, %d frames, consensus + exact-hw opt, %d nz' % (cfg['frames'], used_nz)
    save_variant_json(a.out, a.name, cfg, picked, note)
    print('wrote %s (%d nz)' % (a.out, used_nz))


if __name__ == '__main__':
    main()
