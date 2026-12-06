#!/usr/bin/env python3
# Generator for Bad Apple!! gate-level video ROM and parameter metadata.
# Reads 80x60 1-bit frames (600 bytes/frame, MSB first) and emits src/video_rom.v
# plus a JSON file of parameters and quality metrics.

import argparse
import json
import os
import sys

SONG_DURATION_S = 219.07
SONG_TICK_HZ = 12000
SRC_W = 80
SRC_H = 60
BYTES_PER_FRAME = (SRC_W * SRC_H) // 8
VGA_W = 640
VGA_H = 480

# Full ROM at SIZE=100: Strategy 5, 32x24 effective (16x12 coarse), 204 keyframes; default SIZE=52 (106) is what routes
BASE_KEYFRAMES_BY_RES = {
    (24, 18): 320,
    (32, 24): 204,
    (40, 30): 150,
    (48, 36): 112,
    (64, 48): 84,
}


def load_source_frames(path):
    with open(path, 'rb') as f:
        raw = f.read()
    if len(raw) % BYTES_PER_FRAME != 0:
        raise ValueError('unexpected source size')
    n_frames = len(raw) // BYTES_PER_FRAME
    return raw, n_frames


def decode_frame_rows(raw, fidx):
    # Returns list of 60 80-bit integers where bit (79 - x) is pixel x
    base = fidx * BYTES_PER_FRAME
    rows = []
    for y in range(SRC_H):
        off = base + y * 10
        val = int.from_bytes(raw[off:off + 10], 'big')
        rows.append(val)
    return rows


def build_box_map(src_dim, dst_dim):
    spans = []
    for i in range(dst_dim):
        a = (i * src_dim) // dst_dim
        b = max(a + 1, ((i + 1) * src_dim) // dst_dim)
        spans.append((a, b))
    return spans


def downsample_frame_int(rows80, w, h, x_spans, y_spans):
    # Returns list of h integers, where bit x (LSB=0) is pixel x
    out = []
    for y0, y1 in y_spans:
        row_bits = 0
        ny = y1 - y0
        slice_rows = rows80[y0:y1]
        for x, (x0, x1) in enumerate(x_spans):
            nx = x1 - x0
            shift = SRC_W - x1
            mask = (1 << nx) - 1
            ones = 0
            for r in slice_rows:
                ones += ((r >> shift) & mask).bit_count()
            if ones * 2 >= nx * ny:
                row_bits |= 1 << x
        out.append(row_bits)
    return out


def scale2x_frame_int(rows_lo, w_lo, h_lo):
    # Exact symmetric 4-neighbor Scale2x/EPX corner rounding.
    # Input: h_lo rows, bit lx = coarse pixel lx (0..w_lo-1).
    # Output: 2*h_lo rows, bit x = effective pixel x (0..2*w_lo-1).
    out = []
    for y in range(h_lo * 2):
        ly = y >> 1
        if (y & 1) == 0:
            ny = 0 if ly == 0 else ly - 1
        else:
            ny = h_lo - 1 if ly == h_lo - 1 else ly + 1
        rc = rows_lo[ly]
        rn = rows_lo[ny]
        row_hi = 0
        for x in range(w_lo * 2):
            lx = x >> 1
            if (x & 1) == 0:
                nx = 0 if lx == 0 else lx - 1
            else:
                nx = w_lo - 1 if lx == w_lo - 1 else lx + 1
            c = (rc >> lx) & 1
            h_nb = (rc >> nx) & 1
            v_nb = (rn >> lx) & 1
            d_nb = (rn >> nx) & 1
            px = h_nb if (h_nb == v_nb and h_nb == d_nb) else c
            if px:
                row_hi |= 1 << x
        out.append(row_hi)
    return out


def best_span_for_band(rows_hi, w, h, band_idx, n_bands):
    y0 = (band_idx * h) // n_bands
    y1 = ((band_idx + 1) * h) // n_bands
    n_rows = y1 - y0
    col_ones = [0] * w
    for y in range(y0, y1):
        r = rows_hi[y]
        for x in range(w):
            if (r >> x) & 1:
                col_ones[x] += 1
    best_score = -1
    best_cfg = (0, 0, 0)
    for pol in (0, 1):
        if pol == 0:
            base = sum(n_rows - c for c in col_ones)
            deltas = [2 * c - n_rows for c in col_ones]
        else:
            base = sum(col_ones)
            deltas = [n_rows - 2 * c for c in col_ones]
        cur = 0
        cur_s = 0
        mx = 0
        ms = 0
        me = 0
        for x, d in enumerate(deltas):
            if cur + d > 0:
                cur += d
                if cur > mx:
                    mx = cur
                    ms = cur_s
                    me = x + 1
            else:
                cur = 0
                cur_s = x + 1
        if base + mx > best_score:
            best_score = base + mx
            best_cfg = (pol, ms, me)
    return best_cfg


def render_3b_frame_int(bands_a, bands_b, alpha, w, h, n_bands):
    out = []
    for y in range(h):
        b = min(n_bands - 1, (y * n_bands) // h)
        p0, s0, e0 = bands_a[b]
        p1, s1, e1 = bands_b[b]
        if p0 == p1 and e0 > s0 and e1 > s1:
            pol = p0
            s = ((4 - alpha) * s0 + alpha * s1) >> 2
            e = ((4 - alpha) * e0 + alpha * e1) >> 2
        elif alpha < 2:
            pol, s, e = p0, s0, e0
        else:
            pol, s, e = p1, s1, e1
        row_bits = 0
        for x in range(w):
            in_sp = (x >= s) and (x < e)
            px = (0 if in_sp else 1) if pol else (1 if in_sp else 0)
            if px:
                row_bits |= 1 << x
        out.append(row_bits)
    return out


def compute_vga_geometry(w_hi, h_hi):
    scale = min(VGA_W // w_hi, VGA_H // h_hi)
    disp_w = w_hi * scale
    disp_h = h_hi * scale
    x_off = (VGA_W - disp_w) // 2
    y_off = (VGA_H - disp_h) // 2
    return scale, x_off, y_off, disp_w, disp_h


def kf_index_at_ticks(params, song_ticks):
    n_kf = params['keyframes']
    ticks_per_kf = params['ticks_per_kf']
    if params.get('clip_mode', False):
        clip_ticks = n_kf * ticks_per_kf
        start_ticks = params['clip_start_ticks']
        phase_ticks = (song_ticks - start_ticks) % clip_ticks
        return phase_ticks // ticks_per_kf
    return min(n_kf - 1, song_ticks // ticks_per_kf)


def build_strategy5_keyframes(raw, n_src, w_hi, h_hi, n_kf, select_mode,
                              clip_mode=False, clip_start_ticks=0, ticks_per_kf=0):
    w_lo = w_hi // 2
    h_lo = h_hi // 2
    x_lo = build_box_map(SRC_W, w_lo)
    y_lo = build_box_map(SRC_H, h_lo)
    x_hi = build_box_map(SRC_W, w_hi)
    y_hi = build_box_map(SRC_H, h_hi)

    total_song_ticks = int(round(SONG_DURATION_S * SONG_TICK_HZ))

    kf_lo = []
    kf_rec = []
    kf_target_hi = []
    kf_mid_hi = []

    for k in range(n_kf):
        if clip_mode:
            t0 = clip_start_ticks + k * ticks_per_kf
            t1 = clip_start_ticks + (k + 1) * ticks_per_kf
            f0 = max(0, min(n_src - 1, (t0 * n_src) // total_song_ticks))
            f1 = max(f0 + 1, min(n_src, (t1 * n_src) // total_song_ticks))
        else:
            f0 = (k * n_src) // n_kf
            f1 = max(f0 + 1, ((k + 1) * n_src) // n_kf)
        mid = min(n_src - 1, (f0 + f1) // 2)
        mid_rows80 = decode_frame_rows(raw, mid)
        mid_hi = downsample_frame_int(mid_rows80, w_hi, h_hi, x_hi, y_hi)
        kf_mid_hi.append(mid_hi)

        if select_mode == 'midpoint':
            g_lo = downsample_frame_int(mid_rows80, w_lo, h_lo, x_lo, y_lo)
            tgt_hi = mid_hi
        else:
            idxs = list(range(f0, f1))
            if not idxs:
                idxs = [mid]
            lo_list = []
            hi_list = []
            for fi in idxs:
                r80 = decode_frame_rows(raw, fi)
                lo_list.append(downsample_frame_int(r80, w_lo, h_lo, x_lo, y_lo))
                hi_list.append(downsample_frame_int(r80, w_hi, h_hi, x_hi, y_hi))
            half = len(idxs)
            g_lo = []
            for yy in range(h_lo):
                rb = 0
                for xx in range(w_lo):
                    cnt = sum((g[yy] >> xx) & 1 for g in lo_list)
                    if cnt * 2 >= half:
                        rb |= 1 << xx
                g_lo.append(rb)
            tgt_hi = []
            for yy in range(h_hi):
                rb = 0
                for xx in range(w_hi):
                    cnt = sum((g[yy] >> xx) & 1 for g in hi_list)
                    if cnt * 2 >= half:
                        rb |= 1 << xx
                tgt_hi.append(rb)

        rec = scale2x_frame_int(g_lo, w_lo, h_lo)
        kf_lo.append(g_lo)
        kf_rec.append(rec)
        kf_target_hi.append(tgt_hi)

    # Static per-keyframe accuracy against both keyframe target and midpoint snapshot
    tot_static = n_kf * w_hi * h_hi
    err_tgt = 0
    err_mid = 0
    for k in range(n_kf):
        rec = kf_rec[k]
        tgt = kf_target_hi[k]
        mid_g = kf_mid_hi[k]
        for yy in range(h_hi):
            err_tgt += (rec[yy] ^ tgt[yy]).bit_count()
            err_mid += (rec[yy] ^ mid_g[yy]).bit_count()
    static_target_acc = 100.0 * (tot_static - err_tgt) / tot_static
    static_mid_acc = 100.0 * (tot_static - err_mid) / tot_static

    # Time-averaged pixel accuracy across the evaluated span (clip window or full 219 s)
    err_time = 0
    if clip_mode:
        clip_ticks = n_kf * ticks_per_kf
        fi0 = max(0, min(n_src - 1, (clip_start_ticks * n_src) // total_song_ticks))
        fi1 = max(fi0 + 1, min(n_src, ((clip_start_ticks + clip_ticks) * n_src) // total_song_ticks))
        eval_frames = range(fi0, fi1)
    else:
        eval_frames = range(n_src)
    for fi in eval_frames:
        if clip_mode:
            t_fi = (fi * total_song_ticks) // n_src
            k = min(n_kf - 1, max(0, (t_fi - clip_start_ticks) // ticks_per_kf))
        else:
            k = min(n_kf - 1, (fi * n_kf) // n_src)
        rec = kf_rec[k]
        src_hi = downsample_frame_int(decode_frame_rows(raw, fi), w_hi, h_hi, x_hi, y_hi)
        for yy in range(h_hi):
            err_time += (rec[yy] ^ src_hi[yy]).bit_count()
    tot_time = len(eval_frames) * w_hi * h_hi
    time_avg_acc = 100.0 * (tot_time - err_time) / tot_time

    return kf_lo, kf_rec, {
        'time_avg_accuracy_pct': round(time_avg_acc, 3),
        'static_kf_accuracy_pct': round(static_target_acc, 3),
        'static_midpoint_accuracy_pct': round(static_mid_acc, 3),
    }


def evaluate_strategy3b(raw, n_src, w_hi, h_hi, n_kf, n_bands):
    x_hi = build_box_map(SRC_W, w_hi)
    y_hi = build_box_map(SRC_H, h_hi)

    kf_bands = []
    tot_static = n_kf * w_hi * h_hi
    err_static = 0
    for k in range(n_kf):
        fi = min(n_src - 1, (k * n_src) // n_kf)
        g_hi = downsample_frame_int(decode_frame_rows(raw, fi), w_hi, h_hi, x_hi, y_hi)
        bs = [best_span_for_band(g_hi, w_hi, h_hi, b, n_bands) for b in range(n_bands)]
        kf_bands.append(bs)
        rec = render_3b_frame_int(bs, bs, 0, w_hi, h_hi, n_bands)
        for yy in range(h_hi):
            err_static += (rec[yy] ^ g_hi[yy]).bit_count()
    static_acc = 100.0 * (tot_static - err_static) / tot_static

    err_time = 0
    n_sub = n_kf * 4
    for fi in range(n_src):
        idx4 = min(n_sub - 1, (fi * n_sub) // n_src)
        kf0 = idx4 >> 2
        kf1 = min(n_kf - 1, kf0 + 1)
        alpha = idx4 & 3
        rec = render_3b_frame_int(kf_bands[kf0], kf_bands[kf1], alpha, w_hi, h_hi, n_bands)
        g_hi = downsample_frame_int(decode_frame_rows(raw, fi), w_hi, h_hi, x_hi, y_hi)
        for yy in range(h_hi):
            err_time += (rec[yy] ^ g_hi[yy]).bit_count()
    tot_time = n_src * w_hi * h_hi
    time_avg_acc = 100.0 * (tot_time - err_time) / tot_time

    return kf_bands, {
        'time_avg_accuracy_pct': round(time_avg_acc, 3),
        'static_kf_accuracy_pct': round(static_acc, 3),
    }


def emit_strategy5_verilog(out_path, kf_lo, params):
    w_lo = params['coarse_width']
    h_lo = params['coarse_height']
    n_kf = params['keyframes']
    kfb = max(1, (n_kf - 1).bit_length())
    tb = max(1, (params['ticks_per_kf'] - 1).bit_length())
    yb = max(1, (h_lo - 1).bit_length())
    ab = kfb + yb
    clip_mode = params.get('clip_mode', False)
    init_kf = params.get('init_kf', 0)
    init_tick = params.get('init_tick', 0)

    if clip_mode:
        span_desc = 'Clip [%.2fs, %.2fs) (%.2fs) time-averaged accuracy' % (
            params['clip_start_s'],
            params['clip_start_s'] + params['clip_actual_s'],
            params['clip_actual_s'],
        )
    else:
        span_desc = 'Full %.2fs time-averaged accuracy' % params['song_duration_s']

    lines = [
        '/*',
        ' * Auto-generated by tools/gen_video_rom.py - DO NOT EDIT BY HAND.',
        ' * Strategy 5: half-resolution keyframe Boolean ROM + Scale2x.',
        ' * Effective resolution: %dx%d (coarse %dx%d), %d keyframes (%.3f fps).' % (
            params['eff_width'], params['eff_height'], w_lo, h_lo, n_kf, params['fps']
        ),
        ' * %s: %.2f%% | Static KF accuracy: %.2f%%.' % (
            span_desc, params['time_avg_accuracy_pct'], params['static_kf_accuracy_pct']
        ),
        ' * SPDX-License-Identifier: Apache-2.0',
        ' */',
        '',
        '`default_nettype none',
        '',
        'module video_rom_cfg (',
        '    output wire [9:0]  n_kf_m1,',
        '    output wire [9:0]  kf_mask,',
        '    output wire [15:0] ticks_per_kf_m1,',
        '    output wire [15:0] tick_mask,',
        '    output wire [9:0]  init_kf,',
        '    output wire [15:0] init_tick,',
        '    output wire        clip_loop,',
        '    output wire [4:0]  w_lo_m1,',
        '    output wire [4:0]  h_lo_m1,',
        '    output wire [31:0] w_mask,',
        '    output wire [4:0]  scale_m1,',
        '    output wire [9:0]  x_off,',
        '    output wire [9:0]  x_end,',
        '    output wire [9:0]  y_off,',
        '    output wire [9:0]  y_end',
        ');',
        '    assign n_kf_m1         = 10\'d%d;' % (n_kf - 1),
        '    assign kf_mask         = 10\'h%03x;' % ((1 << kfb) - 1),
        '    assign ticks_per_kf_m1 = 16\'d%d;' % (params['ticks_per_kf'] - 1),
        '    assign tick_mask       = 16\'h%04x;' % ((1 << tb) - 1),
        '    assign init_kf         = 10\'d%d;' % init_kf,
        '    assign init_tick       = 16\'d%d;' % init_tick,
        '    assign clip_loop       = 1\'b%d;' % (1 if clip_mode else 0),
        '    assign w_lo_m1         = 5\'d%d;' % (w_lo - 1),
        '    assign h_lo_m1         = 5\'d%d;' % (h_lo - 1),
        '    assign w_mask          = 32\'h%08x;' % ((1 << w_lo) - 1),
        '    assign scale_m1        = 5\'d%d;' % (params['vga_scale'] - 1),
        '    assign x_off           = 10\'d%d;' % params['vga_x_off'],
        '    assign x_end           = 10\'d%d;' % (params['vga_x_off'] + params['vga_disp_w']),
        '    assign y_off           = 10\'d%d;' % params['vga_y_off'],
        '    assign y_end           = 10\'d%d;' % (params['vga_y_off'] + params['vga_disp_h']),
        'endmodule',
        '',
        'module video_rom (',
        '    input  wire [9:0]  kf,',
        '    input  wire [4:0]  y,',
        '    output wire [31:0] row',
        ');',
        '    wire [%d:0] addr = {kf[%d:0], y[%d:0]};' % (ab - 1, kfb - 1, yb - 1),
        '    reg [%d:0] row_lo;' % (w_lo - 1),
        '',
        '    always @(*) begin',
        '        case (addr)',
    ]

    for k in range(n_kf):
        g_lo = kf_lo[k]
        for yy in range(h_lo):
            addr = (k << yb) | yy
            val = g_lo[yy]
            bits = ''.join('1' if (val >> x) & 1 else '0' for x in range(w_lo - 1, -1, -1))
            lines.append('            %d\'d%d: row_lo = %d\'b%s;' % (ab, addr, w_lo, bits))

    lines.extend([
        '            default: row_lo = %d\'bx;' % w_lo,
        '        endcase',
        '    end',
        '',
    ])

    if w_lo < 32:
        lines.append('    assign row = {%d\'b0, row_lo};' % (32 - w_lo))
    else:
        lines.append('    assign row = row_lo;')

    unused_parts = []
    if kfb < 10:
        unused_parts.append('kf[9:%d]' % kfb)
    if yb < 5:
        unused_parts.append('y[4:%d]' % yb)
    if unused_parts:
        lines.append('    wire _unused = &{%s, 1\'b0};' % ', '.join(unused_parts))

    lines.extend([
        'endmodule',
        '',
        '`default_nettype wire',
        '',
    ])

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w') as f:
        f.write('\n'.join(lines))


def emit_strategy3b_verilog(out_path, kf_bands, params):
    n_kf = params['keyframes']
    n_bands = params['bands']
    w_hi = params['eff_width']
    kfb = max(1, (n_kf - 1).bit_length())
    bb = max(1, (n_bands - 1).bit_length())
    xb = max(1, (w_hi - 1).bit_length())
    bw = 1 + 2 * xb
    ab = kfb + bb

    lines = [
        '/*',
        ' * Auto-generated by tools/gen_video_rom.py (Strategy 3b: polarity-aware band contour).',
        ' * Effective resolution: %dx%d, %d bands, %d keyframes.' % (
            w_hi, params['eff_height'], n_bands, n_kf
        ),
        ' * SPDX-License-Identifier: Apache-2.0',
        ' */',
        '',
        '`default_nettype none',
        '',
        'module video_rom_3b (',
        '    input  wire [%d:0] kf,' % (kfb - 1),
        '    input  wire [%d:0] band,' % (bb - 1),
        '    output reg  [%d:0] data' % (bw - 1),
        ');',
        '    always @(*) begin',
        '        case ({kf, band})',
    ]
    for k in range(n_kf):
        for b in range(n_bands):
            pol, s, e = kf_bands[k][b]
            s_c = min(w_hi - 1, s)
            e_c = min(w_hi - 1, e)
            addr = (k << bb) | b
            val = (pol << (2 * xb)) | (s_c << xb) | e_c
            lines.append('            %d\'d%d: data = %d\'d%d;' % (ab, addr, bw, val))
    lines.extend([
        '            default: data = %d\'bx;' % bw,
        '        endcase',
        '    end',
        'endmodule',
        '',
        '`default_nettype wire',
        '',
    ])
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w') as f:
        f.write('\n'.join(lines))


def render_vga_frame_from_params(params, kf_idx, hard_edges=False, frame_odd=0):
    # Pure-Python reference matching src/video_core.v pixel-for-pixel at 640x480.
    w_lo = params['coarse_width']
    h_lo = params['coarse_height']
    scale = params['vga_scale']
    scale_m1 = scale - 1
    x_off = params['vga_x_off']
    y_off = params['vga_y_off']
    disp_w = params['vga_disp_w']
    disp_h = params['vga_disp_h']
    kf_idx = max(0, min(params['keyframes'] - 1, kf_idx))
    rows_lo = params['coarse_rows'][kf_idx]

    if hard_edges:
        rows_hi = scale2x_frame_int(rows_lo, w_lo, h_lo)
        frame = []
        for vy in range(VGA_H):
            if vy < y_off or vy >= y_off + disp_h:
                frame.append(bytes(VGA_W))
                continue
            ey = (vy - y_off) // scale
            row_bits = rows_hi[ey]
            row_out = bytearray(VGA_W)
            for ex in range(w_lo * 2):
                if (row_bits >> ex) & 1:
                    x0 = x_off + ex * scale
                    row_out[x0:x0 + scale] = b'\xff' * scale
            frame.append(bytes(row_out))
        return frame

    diag_off = scale_m1 - 3
    diag_hi = diag_off + 6
    edge_lut = (7, 9, 11, 12)
    lut85 = (0, 85, 170, 255)
    f_odd = 1 if frame_odd else 0

    frame = []
    for vy in range(VGA_H):
        if vy < y_off or vy >= y_off + disp_h:
            frame.append(bytes(VGA_W))
            continue
        ey = (vy - y_off) // scale
        y_sub_raw = (vy - y_off) % scale
        ly = ey >> 1
        y_half = ey & 1
        ny = (h_lo - 1 if ly == h_lo - 1 else ly + 1) if y_half else (0 if ly == 0 else ly - 1)
        v = (scale_m1 - y_sub_raw) if y_half else y_sub_raw
        rc = rows_lo[ly]
        rn = rows_lo[ny]
        y0 = vy & 1
        row_out = bytearray(VGA_W)
        for vx in range(x_off, x_off + disp_w):
            ex = (vx - x_off) // scale
            x_sub_raw = (vx - x_off) % scale
            lx = ex >> 1
            x_half = ex & 1
            nx = (w_lo - 1 if lx == w_lo - 1 else lx + 1) if x_half else (0 if lx == 0 else lx - 1)
            u = (scale_m1 - x_sub_raw) if x_half else x_sub_raw

            c_px = (rc >> lx) & 1
            h_nb = (rc >> nx) & 1
            v_nb = (rn >> lx) & 1
            d_nb = (rn >> nx) & 1

            ch = h_nb ^ c_px
            cv = v_nb ^ c_px
            cd = d_nb ^ c_px
            sum_uv = u + v

            if ch and cv and cd:
                if sum_uv < diag_off:
                    l_c = 0
                elif sum_uv >= diag_hi:
                    l_c = 12
                else:
                    l_c = (sum_uv - diag_off) << 1
            elif ch and (not cv) and cd:
                l_c = 12 if u >= 3 else edge_lut[u]
            elif (not ch) and cv and cd:
                l_c = 12 if v >= 3 else edge_lut[v]
            elif ch and cv and (not cd):
                l_c = 12 if sum_uv >= 3 else edge_lut[sum_uv]
            else:
                l_c = 12

            grey = l_c if c_px else (12 - l_c)
            x0 = vx & 1
            t = ((x0 ^ y0) << 1) | y0
            if f_odd:
                t = 3 - t
            px2 = (grey + t) >> 2
            row_out[vx] = lut85[px2]
        frame.append(bytes(row_out))
    return frame


def parse_args(argv):
    p = argparse.ArgumentParser(description='Generate Bad Apple!! gate-level video ROM.')
    p.add_argument('--input', default='.scratch/exp/fetched/badapple80x60.bin',
                   help='Path to 80x60 1-bit Bad Apple frames binary')
    p.add_argument('--out-verilog', default='src/video_rom.v',
                   help='Output Verilog ROM file path')
    p.add_argument('--out-json', default='tools/video_params.json',
                   help='Output parameter and metrics JSON path')
    p.add_argument('--strategy', choices=['5', '3b'], default='5',
                   help='Encoding strategy: 5 (half-res + Scale2x) or 3b (band contour LERP)')
    p.add_argument('--res', default='32x24',
                   help='Effective resolution WxH (e.g. 32x24, 40x30, 48x36, 64x48)')
    p.add_argument('--keyframes', type=int, default=0,
                   help='Explicit keyframe count (overrides --size and --fps)')
    p.add_argument('--fps', type=float, default=0.0,
                   help='Target keyframe fps (over 219.07s, or clip length if --clip-seconds is set)')
    p.add_argument('--clip-start', type=float, default=0.0,
                   help='Start time in seconds of real-motion clip window')
    p.add_argument('--clip-seconds', type=float, default=0.0,
                   help='Length in seconds of real-motion clip window (0 = full song)')
    p.add_argument('--size', type=int, default=52,
                   help='Single SIZE knob (10..100) to scale ROM size down cleanly')
    p.add_argument('--select', choices=['consensus', 'midpoint'], default='consensus',
                   help='Keyframe selection mode for Strategy 5')
    p.add_argument('--bands', type=int, default=8,
                   help='Number of horizontal bands for Strategy 3b')
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    parts = args.res.lower().split('x')
    if len(parts) != 2:
        raise ValueError('res must be WxH')
    w_hi = int(parts[0])
    h_hi = int(parts[1])
    if (w_hi % 2) != 0 or (h_hi % 2) != 0:
        raise ValueError('effective resolution must be even')

    raw, n_src = load_source_frames(args.input)
    clip_mode = args.clip_seconds > 0.0

    if clip_mode:
        if args.clip_start < 0.0 or args.clip_start + args.clip_seconds > SONG_DURATION_S + 0.01:
            raise ValueError('clip window must lie within [0, %.2f]' % SONG_DURATION_S)
        if args.keyframes > 0:
            n_kf = args.keyframes
            ticks_per_kf = max(1, int(round(args.clip_seconds * SONG_TICK_HZ / float(n_kf))))
        elif args.fps > 0.0:
            ticks_per_kf = max(1, int(round(SONG_TICK_HZ / args.fps)))
            n_kf = max(2, int(round(args.clip_seconds * SONG_TICK_HZ / float(ticks_per_kf))))
        else:
            raise ValueError('clip mode requires --fps or --keyframes')
        clip_start_ticks = int(round(args.clip_start * SONG_TICK_HZ))
        clip_ticks = n_kf * ticks_per_kf
        init_offset = (-clip_start_ticks) % clip_ticks
        init_kf = init_offset // ticks_per_kf
        init_tick = init_offset % ticks_per_kf
        fps = SONG_TICK_HZ / float(ticks_per_kf)
        clip_actual_s = clip_ticks / float(SONG_TICK_HZ)
    else:
        if args.keyframes > 0:
            n_kf = args.keyframes
        elif args.fps > 0.0:
            n_kf = max(16, int(round(args.fps * SONG_DURATION_S)))
        else:
            base_kf = BASE_KEYFRAMES_BY_RES.get((w_hi, h_hi), 272)
            n_kf = max(16, int(round(base_kf * args.size / 100.0)))
        total_song_ticks = int(round(SONG_DURATION_S * SONG_TICK_HZ))
        ticks_per_kf = max(1, int(round(total_song_ticks / float(n_kf))))
        clip_start_ticks = 0
        init_kf = 0
        init_tick = 0
        fps = n_kf / SONG_DURATION_S
        clip_actual_s = SONG_DURATION_S

    if n_kf > 1024:
        raise ValueError('keyframes must be <= 1024 for 10-bit index')

    scale, x_off, y_off, disp_w, disp_h = compute_vga_geometry(w_hi, h_hi)

    params = {
        'strategy': args.strategy,
        'size_knob': args.size,
        'select_mode': args.select,
        'clip_mode': clip_mode,
        'clip_start_s': round(args.clip_start, 4) if clip_mode else 0.0,
        'clip_seconds_s': round(args.clip_seconds, 4) if clip_mode else SONG_DURATION_S,
        'clip_actual_s': round(clip_actual_s, 4),
        'clip_start_ticks': clip_start_ticks,
        'init_kf': init_kf,
        'init_tick': init_tick,
        'eff_width': w_hi,
        'eff_height': h_hi,
        'coarse_width': w_hi // 2,
        'coarse_height': h_hi // 2,
        'keyframes': n_kf,
        'fps': round(fps, 4),
        'song_duration_s': SONG_DURATION_S,
        'song_tick_hz': SONG_TICK_HZ,
        'ticks_per_kf': ticks_per_kf,
        'vga_scale': scale,
        'vga_x_off': x_off,
        'vga_y_off': y_off,
        'vga_disp_w': disp_w,
        'vga_disp_h': disp_h,
        'source_frames': n_src,
    }

    if args.strategy == '5':
        kf_lo, _, metrics = build_strategy5_keyframes(
            raw, n_src, w_hi, h_hi, n_kf, args.select,
            clip_mode=clip_mode,
            clip_start_ticks=clip_start_ticks,
            ticks_per_kf=ticks_per_kf,
        )
        params.update(metrics)
        emit_strategy5_verilog(args.out_verilog, kf_lo, params)
        # Store compact coarse rows in JSON for exact reference frame rendering
        params_json = dict(params)
        params_json['coarse_rows'] = kf_lo
    else:
        params['bands'] = args.bands
        kf_bands, metrics = evaluate_strategy3b(
            raw, n_src, w_hi, h_hi, n_kf, args.bands
        )
        params.update(metrics)
        emit_strategy3b_verilog(args.out_verilog, kf_bands, params)
        params_json = dict(params)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, 'w') as f:
        json.dump(params_json, f, indent=2)

    if clip_mode:
        print('Strategy %s | CLIP [%.2fs, %.2fs) (%.2fs) | %dx%d eff (%dx%d coarse) | %d kf (%.3f fps)' % (
            params['strategy'], args.clip_start, args.clip_start + clip_actual_s,
            clip_actual_s, w_hi, h_hi, w_hi // 2, h_hi // 2, n_kf, fps
        ))
        print('VGA %dx%d scale=%dx offset=(%d,%d) | ticks_per_kf=%d | init_kf=%d init_tick=%d' % (
            disp_w, disp_h, scale, x_off, y_off, ticks_per_kf, init_kf, init_tick
        ))
        print('Clip time-averaged accuracy: %.3f%% | Static KF accuracy: %.3f%%' % (
            params['time_avg_accuracy_pct'], params['static_kf_accuracy_pct']
        ))
    else:
        print('Strategy %s | %dx%d eff (%dx%d coarse) | %d kf (%.3f fps) | SIZE=%d' % (
            params['strategy'], w_hi, h_hi, w_hi // 2, h_hi // 2, n_kf, fps, args.size
        ))
        print('VGA %dx%d scale=%dx offset=(%d,%d) | ticks_per_kf=%d' % (
            disp_w, disp_h, scale, x_off, y_off, ticks_per_kf
        ))
        print('Time-averaged accuracy (219.07s): %.3f%% | Static KF accuracy: %.3f%%' % (
            params['time_avg_accuracy_pct'], params['static_kf_accuracy_pct']
        ))
    return 0


if __name__ == '__main__':
    sys.exit(main())
