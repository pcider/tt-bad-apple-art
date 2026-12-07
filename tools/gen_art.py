#!/usr/bin/env python3
# Generate Bad Apple!! silicon art macro (GDS, LEF, Verilog blackbox) for Tiny Tapeout GF180 (gf180mcuD).

import argparse
import ast
import json
import math
import os
import struct
import subprocess
import sys
import zipfile

TILE_SIZES_UM = {
    '1x1': (346.64, 160.72),
    '1x2': (346.64, 325.36),
    '2x2': (711.20, 325.36),
    '4x6': (1440.32, 1148.56),
}

MARGIN_LEFT_UM = 12.50
MARGIN_RIGHT_UM = 12.50
MARGIN_BOTTOM_UM = 4.50
MARGIN_TOP_UM = 5.50

PR_BOUNDARY_LAYER = (0, 0)
GRID_NM = 5

LAYER_PRESETS = {
    'Metal3': {
        'gds': (42, 0),
        'lef_name': 'Metal3',
        'min_width_um': 0.28,
        'min_space_um': 0.28,
        'wide_space_um': 0.30,
        'min_area_um2': 0.1444,
    },
    'Metal4': {
        'gds': (46, 0),
        'lef_name': 'Metal4',
        'min_width_um': 0.28,
        'min_space_um': 0.28,
        'wide_space_um': 0.30,
        'min_area_um2': 0.1444,
    },
    'Metal5': {
        'gds': (81, 0),
        'lef_name': 'Metal5',
        'min_width_um': 0.44,
        'min_space_um': 0.46,
        'wide_space_um': 0.60,
        'min_area_um2': 0.5625,
    },
}

CELL_NAME = 'badapple_art'
VIDEO_DURATION_FALLBACK_S = 219.0

FONT_5X7 = {
    'A': ['01110', '10001', '10001', '11111', '10001', '10001', '10001'],
    'B': ['11110', '10001', '10001', '11110', '10001', '10001', '11110'],
    'C': ['01110', '10001', '10000', '10000', '10000', '10001', '01110'],
    'D': ['11110', '10001', '10001', '10001', '10001', '10001', '11110'],
    'E': ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    'F': ['11111', '10000', '10000', '11110', '10000', '10000', '10000'],
    'G': ['01110', '10001', '10000', '10111', '10001', '10001', '01110'],
    'H': ['10001', '10001', '10001', '11111', '10001', '10001', '10001'],
    'I': ['11111', '00100', '00100', '00100', '00100', '00100', '11111'],
    'J': ['00111', '00010', '00010', '00010', '10010', '10010', '01100'],
    'K': ['10001', '10010', '10100', '11000', '10100', '10010', '10001'],
    'L': ['10000', '10000', '10000', '10000', '10000', '10000', '11111'],
    'M': ['10001', '11011', '10101', '10101', '10001', '10001', '10001'],
    'N': ['10001', '11001', '10101', '10011', '10001', '10001', '10001'],
    'O': ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    'P': ['11110', '10001', '10001', '11110', '10000', '10000', '10000'],
    'Q': ['01110', '10001', '10001', '10001', '10101', '10010', '01101'],
    'R': ['11110', '10001', '10001', '11110', '10100', '10010', '10001'],
    'S': ['01111', '10000', '10000', '01110', '00001', '00001', '11110'],
    'T': ['11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    'U': ['10001', '10001', '10001', '10001', '10001', '10001', '01110'],
    'V': ['10001', '10001', '10001', '10001', '10001', '01010', '00100'],
    'W': ['10001', '10001', '10001', '10101', '10101', '11011', '10001'],
    'X': ['10001', '10001', '01010', '00100', '01010', '10001', '10001'],
    'Y': ['10001', '10001', '01010', '00100', '00100', '00100', '00100'],
    'Z': ['11111', '00001', '00010', '00100', '01000', '10000', '11111'],
    '0': ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    '1': ['00100', '01100', '00100', '00100', '00100', '00100', '01110'],
    '2': ['01110', '10001', '00001', '00110', '01000', '10000', '11111'],
    '3': ['11110', '00001', '00001', '01110', '00001', '00001', '11110'],
    '4': ['00010', '00110', '01010', '10010', '11111', '00010', '00010'],
    '5': ['11111', '10000', '11110', '00001', '00001', '10001', '01110'],
    '6': ['01110', '10000', '11110', '10001', '10001', '10001', '01110'],
    '7': ['11111', '00001', '00010', '00100', '01000', '01000', '01000'],
    '8': ['01110', '10001', '10001', '01110', '10001', '10001', '01110'],
    '9': ['01110', '10001', '10001', '01111', '00001', '00001', '01110'],
    '!': ['00100', '00100', '00100', '00100', '00100', '00000', '00100'],
    '-': ['00000', '00000', '00000', '11111', '00000', '00000', '00000'],
    '/': ['00001', '00010', '00010', '00100', '01000', '01000', '10000'],
    ':': ['00000', '00100', '00100', '00000', '00100', '00100', '00000'],
    '.': ['00000', '00000', '00000', '00000', '00000', '01100', '01100'],
    '+': ['00000', '00100', '00100', '11111', '00100', '00100', '00000'],
    ' ': ['00000', '00000', '00000', '00000', '00000', '00000', '00000'],
}


def round_up_grid_nm(val_um):
    nm = int(math.ceil(val_um * 1000.0 - 1e-9))
    rem = nm % GRID_NM
    if rem != 0:
        nm += GRID_NM - rem
    return nm


def parse_layer(spec):
    spec = spec.strip()
    if spec in LAYER_PRESETS:
        return LAYER_PRESETS[spec]
    for info in LAYER_PRESETS.values():
        gds_l, gds_d = info['gds']
        if spec == f'{gds_l}/{gds_d}':
            return info
    if '/' in spec:
        parts = spec.split('/')
        if len(parts) == 2:
            lay = int(parts[0])
            dt = int(parts[1])
            for info in LAYER_PRESETS.values():
                if info['gds'] == (lay, dt):
                    return info
            return {
                'gds': (lay, dt),
                'lef_name': f'L{lay}_{dt}',
                'min_width_um': 0.28,
                'min_space_um': 0.28,
                'wide_space_um': 0.30,
                'min_area_um2': 0.1444,
            }
    raise ValueError(f'Unsupported layer specification: {spec}')


def parse_layers(spec):
    parts = [p.strip() for p in spec.split(',') if p.strip()]
    if not parts:
        raise ValueError(f'No layers specified: {spec}')
    layers = []
    seen = set()
    for p in parts:
        info = parse_layer(p)
        if info['gds'] in seen:
            raise ValueError(f'Duplicate GDS layer in --layers: {p}')
        seen.add(info['gds'])
        layers.append(info)
    return layers


def parse_res(res_str):
    parts = res_str.lower().split('x')
    if len(parts) != 2:
        raise ValueError(f'Invalid resolution: {res_str}')
    w = int(parts[0])
    h = int(parts[1])
    if w <= 0 or h <= 0:
        raise ValueError(f'Resolution must be positive: {res_str}')
    return w, h


def center_origin_nm(tile, art_w_nm, art_h_nm):
    die_w_um, die_h_um = TILE_SIZES_UM[tile]
    die_w_nm = int(round(die_w_um * 1000.0))
    die_h_nm = int(round(die_h_um * 1000.0))
    x_off_nm = ((die_w_nm - art_w_nm) // 2 // GRID_NM) * GRID_NM
    y_min_nm = int(round(MARGIN_BOTTOM_UM * 1000.0))
    y_max_nm = die_h_nm - int(round(MARGIN_TOP_UM * 1000.0)) - art_h_nm
    y_off_nm = ((y_min_nm + y_max_nm) // 2 // GRID_NM) * GRID_NM
    if y_off_nm < y_min_nm:
        y_off_nm = y_min_nm
    return x_off_nm, y_off_nm


def compute_grid(tile, frame_w, frame_h, pitch_nm):
    die_w_um, die_h_um = TILE_SIZES_UM[tile]
    usable_w_nm = int(round((die_w_um - MARGIN_LEFT_UM - MARGIN_RIGHT_UM) * 1000.0))
    usable_h_nm = int(round((die_h_um - MARGIN_BOTTOM_UM - MARGIN_TOP_UM) * 1000.0))

    stride_x = frame_w + 3
    stride_y = frame_h + 3

    cols = (usable_w_nm + pitch_nm) // (stride_x * pitch_nm)
    rows = (usable_h_nm + pitch_nm) // (stride_y * pitch_nm)
    if cols < 1 or rows < 1:
        raise ValueError(f'Frame resolution {frame_w}x{frame_h} at pitch {pitch_nm} nm does not fit in {tile}')

    grid_w_px = cols * stride_x - 1
    grid_h_px = rows * stride_y - 1
    art_w_nm = grid_w_px * pitch_nm
    art_h_nm = grid_h_px * pitch_nm
    x_off_nm, y_off_nm = center_origin_nm(tile, art_w_nm, art_h_nm)

    return {
        'tile': tile,
        'die_w_um': die_w_um,
        'die_h_um': die_h_um,
        'cols': cols,
        'rows': rows,
        'n_frames': cols * rows,
        'grid_w_px': grid_w_px,
        'grid_h_px': grid_h_px,
        'art_w_nm': art_w_nm,
        'art_h_nm': art_h_nm,
        'x_off_nm': x_off_nm,
        'y_off_nm': y_off_nm,
    }


def probe_duration_s(video_path):
    cmd = [
        'ffprobe',
        '-v', 'error',
        '-show_entries', 'format=duration',
        '-of', 'default=noprint_wrappers=1:nokey=1',
        video_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode == 0 and res.stdout.strip():
        try:
            return float(res.stdout.strip())
        except ValueError:
            pass
    return VIDEO_DURATION_FALLBACK_S


def extract_frames(video_path, frame_w, frame_h, n_frames, threshold, smart_active=False):
    vf = (
        f'scale={frame_w}:{frame_h}:force_original_aspect_ratio=decrease,'
        f'pad={frame_w}:{frame_h}:(ow-iw)/2:(oh-ih)/2:black,'
        'format=gray'
    )
    cmd = [
        'ffmpeg',
        '-v', 'error',
        '-i', video_path,
        '-vf', vf,
        '-f', 'rawvideo',
        '-pix_fmt', 'gray',
        '-',
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    raw = proc.stdout
    frame_bytes = frame_w * frame_h
    total_frames = len(raw) // frame_bytes
    if total_frames == 0:
        raise RuntimeError(f'ffmpeg decoded 0 frames from {video_path}')

    def black_frac(idx):
        base = idx * frame_bytes
        chunk = raw[base:base + frame_bytes]
        return sum(1 for b in chunk if b < threshold) / float(frame_bytes)

    indices = []
    if n_frames == 1:
        indices.append(total_frames // 2 if smart_active else 0)
    elif not smart_active:
        for i in range(n_frames):
            idx = int(round(i * (total_frames - 1) / (n_frames - 1)))
            indices.append(idx)
    else:
        first_act = 0
        last_act = total_frames - 1
        for i in range(total_frames):
            f = black_frac(i)
            if 0.05 < f < 0.95:
                first_act = i
                break
        for i in range(total_frames - 1, -1, -1):
            f = black_frac(i)
            if 0.05 < f < 0.95:
                last_act = i
                break
        span = max(1, last_act - first_act)
        half_step = max(1, int(span / (2.5 * n_frames)))
        for i in range(n_frames):
            target = first_act + int(round(i * span / (n_frames - 1)))
            bf = black_frac(target)
            if 0.14 <= bf <= 0.86:
                indices.append(target)
                continue
            best_idx = target
            best_score = abs(bf - 0.5)
            lo = max(first_act, target - half_step)
            hi = min(last_act, target + half_step)
            for cand in range(lo, hi + 1):
                cf = black_frac(cand)
                if 0.14 <= cf <= 0.86:
                    score = abs(cand - target) / float(half_step + 1) * 0.25 + abs(cf - 0.5) * 0.25
                    if score < best_score or not (0.14 <= black_frac(best_idx) <= 0.86):
                        best_score = score
                        best_idx = cand
                elif not (0.14 <= black_frac(best_idx) <= 0.86):
                    score = abs(cf - 0.5)
                    if score < best_score:
                        best_score = score
                        best_idx = cand
            indices.append(best_idx)

    frames = []
    for idx in indices:
        base = idx * frame_bytes
        chunk = raw[base:base + frame_bytes]
        grid = []
        for y in range(frame_h):
            row_start = y * frame_w
            row = [1 if chunk[row_start + x] < threshold else 0 for x in range(frame_w)]
            grid.append(row)
        frames.append(grid)

    return frames, total_frames, indices


def load_npz_frames(path, frame_w, frame_h):
    """Read one bool/integer 0/1 array of shape (N, frame_h, frame_w) from an .npz file.

    Implemented with the standard library only: an .npz is a zip archive holding one or
    more .npy files, and the .npy header is a small Python dict literal.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f'frames npz not found: {path}')
    try:
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.endswith('.npy')]
            if not names:
                raise ValueError(f'{path}: npz contains no .npy array')
            if len(names) > 1:
                preferred = [n for n in names if os.path.basename(n) in ('frames.npy', 'arr_0.npy')]
                if len(preferred) != 1:
                    raise ValueError(
                        f'{path}: npz contains multiple arrays ({", ".join(sorted(names))}); '
                        'store the frame list in a single array named frames'
                    )
                name = preferred[0]
            else:
                name = names[0]
            raw = zf.read(name)
    except zipfile.BadZipFile as exc:
        raise ValueError(f'{path}: not an npz (zip) file') from exc

    if raw[:6] != b'\x93NUMPY':
        raise ValueError(f'{path}: member {name} is not a .npy array')
    major = raw[6]
    if major == 1:
        header_len = struct.unpack('<H', raw[8:10])[0]
        data_offset = 10
    elif major in (2, 3):
        header_len = struct.unpack('<I', raw[8:12])[0]
        data_offset = 12
    else:
        raise ValueError(f'{path}: unsupported .npy version {major}')
    header = ast.literal_eval(raw[data_offset:data_offset + header_len].decode('latin1'))
    if header.get('fortran_order'):
        raise ValueError(f'{path}: Fortran-order arrays are not supported')
    dtype = header.get('descr', '')
    shape = tuple(header.get('shape', ()))
    if len(dtype) < 3 or dtype[1] not in 'bui' or dtype[2] != '1':
        raise ValueError(f'{path}: expected a bool/uint8/int8 array, got dtype {dtype}')
    if len(shape) != 3 or shape[1:] != (frame_h, frame_w):
        raise ValueError(
            f'{path}: expected frames of shape (N, {frame_h}, {frame_w}), got {shape}'
        )
    if shape[0] < 1:
        raise ValueError(f'{path}: frame list is empty')
    data = raw[data_offset + header_len:]
    frame_bytes = frame_w * frame_h
    expected = shape[0] * frame_bytes
    if len(data) != expected:
        raise ValueError(f'{path}: expected {expected} data bytes, got {len(data)}')

    frames = []
    for i in range(shape[0]):
        base = i * frame_bytes
        frame = []
        for y in range(frame_h):
            row_base = base + y * frame_w
            frame.append([1 if v else 0 for v in data[row_base:row_base + frame_w]])
        frames.append(frame)
    return frames


def resample_indices(n_src, n_dst):
    if n_dst == 1:
        return [n_src // 2]
    return [int(round(i * (n_src - 1) / (n_dst - 1))) for i in range(n_dst)]


def resample_frames(frames, n_frames):
    """Return exactly n_frames, preserving order and spreading the source evenly."""
    return [frames[i] for i in resample_indices(len(frames), n_frames)]


def fix_diagonals_in_place(buf):
    fh = len(buf)
    fw = len(buf[0])
    added = 0
    changed = True
    while changed:
        changed = False
        for y in range(fh - 1):
            row0 = buf[y]
            row1 = buf[y + 1]
            for x in range(fw - 1):
                a = row0[x]
                b = row0[x + 1]
                c = row1[x]
                d = row1[x + 1]
                if a == 1 and d == 1 and b == 0 and c == 0:
                    row0[x + 1] = 1
                    added += 1
                    changed = True
                elif b == 1 and c == 1 and a == 0 and d == 0:
                    row0[x] = 1
                    added += 1
                    changed = True
    return added


def fix_frame_diagonals(frame, frame_w, frame_h):
    fh = frame_h + 2
    fw = frame_w + 2
    buf = [[1] * fw]
    for y in range(frame_h):
        buf.append([1] + list(frame[y]) + [1])
    buf.append([1] * fw)
    added = fix_diagonals_in_place(buf)
    fixed_inner = [buf[y + 1][1:fw - 1] for y in range(frame_h)]
    return buf, fixed_inner, added


def verify_no_diagonals(canvas):
    grid_h = len(canvas)
    grid_w = len(canvas[0])
    for y in range(grid_h - 1):
        r0 = canvas[y]
        r1 = canvas[y + 1]
        for x in range(grid_w - 1):
            a = r0[x]
            b = r0[x + 1]
            c = r1[x]
            d = r1[x + 1]
            if (a == 1 and d == 1 and b == 0 and c == 0) or (b == 1 and c == 1 and a == 0 and d == 0):
                raise RuntimeError(f'Unresolved diagonal contact at ({x}, {y})')


def text_width_px(text, scale=2, spacing=1):
    if not text:
        return 0
    return (len(text) * (5 + spacing) - spacing) * scale


def draw_text(canvas, text, x0, y0, scale=2, spacing=1, color=1):
    gh = len(canvas)
    gw = len(canvas[0])
    cx = x0
    for ch in text.upper():
        glyph = FONT_5X7.get(ch, FONT_5X7[' '])
        for gy in range(7):
            row_str = glyph[gy]
            for gx in range(5):
                if row_str[gx] == '1':
                    for sy in range(scale):
                        py = y0 + gy * scale + sy
                        if 0 <= py < gh:
                            row = canvas[py]
                            for sx in range(scale):
                                px = cx + gx * scale + sx
                                if 0 <= px < gw:
                                    row[px] = color
        cx += (5 + spacing) * scale


def draw_rect(canvas, x0, y0, x1, y1, color=1):
    for y in range(y0, y1):
        row = canvas[y]
        for x in range(x0, x1):
            row[x] = color


def draw_border_box(canvas, x0, y0, x1, y1, thick=1):
    draw_rect(canvas, x0, y0, x1, y0 + thick, 1)
    draw_rect(canvas, x0, y1 - thick, x1, y1, 1)
    draw_rect(canvas, x0, y0, x0 + thick, y1, 1)
    draw_rect(canvas, x1 - thick, y0, x1, y1, 1)


def draw_banner_box(canvas, x0, y0, x1, y1, left_text, right_text, scale=2, pad_x=6):
    box_h = y1 - y0
    box_w = x1 - x0
    buf = [[0] * box_w for _ in range(box_h)]
    draw_border_box(buf, 0, 0, box_w, box_h, thick=1)
    text_h = 7 * scale
    ty = (box_h - text_h) // 2
    if left_text and right_text:
        draw_text(buf, left_text, pad_x, ty, scale=scale)
        rw = text_width_px(right_text, scale=scale)
        draw_text(buf, right_text, box_w - pad_x - rw, ty, scale=scale)
    elif left_text:
        lw = text_width_px(left_text, scale=scale)
        draw_text(buf, left_text, (box_w - lw) // 2, ty, scale=scale)
    added = fix_diagonals_in_place(buf)
    for y in range(box_h):
        canvas[y0 + y][x0:x1] = buf[y]
    return added


def draw_filmstrip_rows(canvas, framed_bitmaps, cols, rows, frame_w, frame_h, y_start, x_start=0, rail_h=4, strip_gap=2):
    strip_h = frame_h + 2 * rail_h
    divider_w = 2
    endcap_w = 2
    strip_w = endcap_w * 2 + cols * frame_w + (cols - 1) * divider_w
    frame_boxes = []
    idx = 0
    for r in range(rows):
        sy = y_start + r * (strip_h + strip_gap)
        draw_rect(canvas, x_start, sy, x_start + strip_w, sy + strip_h, 1)
        # Punch 2x2 sprocket holes every 4 px in top and bottom rails
        hole_size = 2 if rail_h >= 4 else 1
        hole_step = 4 if rail_h >= 4 else 3
        hy_top = sy + (rail_h - hole_size) // 2
        hy_bot = sy + strip_h - rail_h + (rail_h - hole_size) // 2
        hx = x_start + 2
        while hx + hole_size <= x_start + strip_w - 2:
            draw_rect(canvas, hx, hy_top, hx + hole_size, hy_top + hole_size, 0)
            draw_rect(canvas, hx, hy_bot, hx + hole_size, hy_bot + hole_size, 0)
            hx += hole_step

        for c in range(cols):
            fx = x_start + endcap_w + c * (frame_w + divider_w)
            fy = sy + rail_h
            fb = framed_bitmaps[idx]
            for y in range(frame_h):
                canvas[fy + y][fx:fx + frame_w] = fb[y + 1][1:frame_w + 1]
            frame_boxes.append({'x': fx, 'y': fy, 'w': frame_w, 'h': frame_h})
            idx += 1

    return frame_boxes, strip_w, rows * strip_h + (rows - 1) * strip_gap


def draw_framed_grid(canvas, framed_bitmaps, cols, rows, frame_w, frame_h, x_start, y_start):
    stride_x = frame_w + 3
    stride_y = frame_h + 3
    frame_boxes = []
    idx = 0
    for gr in range(rows):
        oy = y_start + gr * stride_y
        for gc in range(cols):
            ox = x_start + gc * stride_x
            fb = framed_bitmaps[idx]
            for y in range(frame_h + 2):
                canvas[oy + y][ox:ox + frame_w + 2] = fb[y]
            frame_boxes.append({'x': ox + 1, 'y': oy + 1, 'w': frame_w, 'h': frame_h})
            idx += 1
    return frame_boxes


def assemble_grid(framed_bitmaps, cols, rows, frame_w, frame_h):
    stride_x = frame_w + 3
    stride_y = frame_h + 3
    grid_w = cols * stride_x - 1
    grid_h = rows * stride_y - 1
    canvas = [[0] * grid_w for _ in range(grid_h)]
    draw_framed_grid(canvas, framed_bitmaps, cols, rows, frame_w, frame_h, 0, 0)
    verify_no_diagonals(canvas)
    return canvas


def bitmap_to_rects(canvas, pitch_nm):
    grid_h = len(canvas)
    grid_w = len(canvas[0])
    active = {}
    rects = []

    for gy in range(grid_h):
        row = canvas[gy]
        spans = []
        x = 0
        while x < grid_w:
            if row[x] == 1:
                x0 = x
                while x < grid_w and row[x] == 1:
                    x += 1
                spans.append((x0, x))
            else:
                x += 1

        span_set = set(spans)
        finished_keys = [k for k in active if k not in span_set]
        for k in finished_keys:
            y_start, y_end = active.pop(k)
            x0, x1 = k
            rects.append((
                x0 * pitch_nm,
                (grid_h - y_end) * pitch_nm,
                x1 * pitch_nm,
                (grid_h - y_start) * pitch_nm,
            ))

        for k in spans:
            if k in active:
                active[k] = (active[k][0], gy + 1)
            else:
                active[k] = (gy, gy + 1)

    for k, (y_start, y_end) in active.items():
        x0, x1 = k
        rects.append((
            x0 * pitch_nm,
            (grid_h - y_end) * pitch_nm,
            x1 * pitch_nm,
            (grid_h - y_start) * pitch_nm,
        ))

    rects.sort()
    return rects


def encode_gds_real8(val):
    if val == 0.0:
        return b'\x00' * 8
    sign = 0
    if val < 0.0:
        sign = 0x80
        val = -val
    exp16 = 0
    while val >= 1.0:
        val /= 16.0
        exp16 += 1
    while val < 1.0 / 16.0:
        val *= 16.0
        exp16 -= 1
    mant = int(round(val * (1 << 56)))
    if mant == (1 << 56):
        mant >>= 4
        exp16 += 1
    biased = exp16 + 64
    if biased < 0 or biased > 127:
        raise OverflowError('GDS real8 exponent out of range')
    header_byte = sign | biased
    return bytes([header_byte]) + mant.to_bytes(7, 'big')


def gds_record(rec_type, data_type, payload=b''):
    total_len = 4 + len(payload)
    return struct.pack('>HBB', total_len, rec_type, data_type) + payload


def gds_string(rec_type, text):
    raw = text.encode('ascii')
    if len(raw) % 2 == 1:
        raw += b'\x00'
    return gds_record(rec_type, 0x06, raw)


def gds_rect_boundary(layer, datatype, x0, y0, x1, y1):
    xy = struct.pack('>10i', x0, y0, x1, y0, x1, y1, x0, y1, x0, y0)
    return (
        gds_record(0x08, 0x00)
        + gds_record(0x0D, 0x02, struct.pack('>h', layer))
        + gds_record(0x0E, 0x02, struct.pack('>h', datatype))
        + gds_record(0x10, 0x03, xy)
        + gds_record(0x11, 0x00)
    )


def write_gds(path, cell_name, pr_w_nm, pr_h_nm, layer_rects):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ts = struct.pack('>12h', 2026, 1, 1, 0, 0, 0, 2026, 1, 1, 0, 0, 0)
    units_payload = encode_gds_real8(0.001) + encode_gds_real8(1e-9)

    chunks = [
        gds_record(0x00, 0x02, struct.pack('>h', 600)),
        gds_record(0x01, 0x02, ts),
        gds_string(0x02, cell_name),
        gds_record(0x03, 0x05, units_payload),
        gds_record(0x05, 0x02, ts),
        gds_string(0x06, cell_name),
        gds_rect_boundary(PR_BOUNDARY_LAYER[0], PR_BOUNDARY_LAYER[1], 0, 0, pr_w_nm, pr_h_nm),
    ]

    for (lay, dt), rects in layer_rects:
        for x0, y0, x1, y1 in rects:
            chunks.append(gds_rect_boundary(lay, dt, x0, y0, x1, y1))

    chunks.append(gds_record(0x07, 0x00))
    chunks.append(gds_record(0x04, 0x00))

    data = b''.join(chunks)
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)


def write_lef(path, cell_name, width_nm, height_nm, layer_obs):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    w_um = width_nm / 1000.0
    h_um = height_nm / 1000.0
    q = chr(34)
    lines = [
        'VERSION 5.7 ;',
        '  NOWIREEXTENSIONATPIN ON ;',
        f'  DIVIDERCHAR {q}/{q} ;',
        f'  BUSBITCHARS {q}[]{q} ;',
        f'MACRO {cell_name}',
        '  CLASS COVER ;',
        f'  FOREIGN {cell_name} 0.000 0.000 ;',
        '  ORIGIN 0.000 0.000 ;',
        f'  SIZE {w_um:.3f} BY {h_um:.3f} ;',
        '  SYMMETRY X Y ;',
        '  OBS',
    ]
    for lef_layer_name, obs_rects in layer_obs:
        lines.append(f'    LAYER {lef_layer_name} ;')
        for rx0, ry0, rx1, ry1 in obs_rects:
            lines.append(
                f'      RECT {rx0 / 1000.0:.3f} {ry0 / 1000.0:.3f} '
                f'{rx1 / 1000.0:.3f} {ry1 / 1000.0:.3f} ;'
            )
    lines.extend([
        '  END',
        f'END {cell_name}',
        'END LIBRARY',
    ])
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def write_verilog_blackbox(path, cell_name):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    lines = [
        '`default_nettype none',
        '',
        '(* blackbox *) (* keep *)',
        f'module {cell_name} ();',
        'endmodule',
    ]
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def write_source_frames(meta_dir, meta_prefix, meta, inner_frames, sidecar_json=None):
    os.makedirs(meta_dir, exist_ok=True)
    meta_path = os.path.join(meta_dir, f'{meta_prefix}.json')
    bin_path = os.path.join(meta_dir, f'{meta_prefix}.bin')

    with open(meta_path, 'w') as f:
        json.dump(meta, f, indent=2)
        f.write('\n')
    if sidecar_json:
        with open(sidecar_json, 'w') as f:
            json.dump(meta, f, indent=2)
            f.write('\n')

    buf = bytearray()
    for frame in inner_frames:
        for row in frame:
            buf.extend(row)
    with open(bin_path, 'wb') as f:
        f.write(buf)


def build_preset(preset, tile, video_path, threshold, frames_override=None):
    if tile != '1x1':
        raise ValueError(f'Preset {preset} is tuned for 1x1 tiles')
    if frames_override is not None and preset not in ('dense40', 'm3m4_split'):
        raise ValueError('--frames-from is only supported for the 32x24 presets (dense40, m3m4_split)')

    if preset == 'filmstrip':
        pitch_nm = 560
        frame_w, frame_h = 48, 36
        cols, rows = 11, 5
        total_frames = cols * rows
        raw_frames, total_video_frames, frame_indices = extract_frames(
            video_path, frame_w, frame_h, total_frames, threshold, smart_active=True
        )
        framed_bitmaps = []
        inner_frames = []
        drc_added = 0
        for f in raw_frames:
            fb, fixed_inner, added = fix_frame_diagonals(f, frame_w, frame_h)
            framed_bitmaps.append(fb)
            inner_frames.append(fixed_inner)
            drc_added += added

        grid_w = 2 * 2 + cols * frame_w + (cols - 1) * 2
        top_h = 25
        bot_h = 12
        strip_h = frame_h + 8
        strips_total_h = rows * strip_h + (rows - 1) * 2
        grid_h = top_h + 2 + strips_total_h + 2 + bot_h
        canvas = [[0] * grid_w for _ in range(grid_h)]

        drc_added += draw_banner_box(canvas, 0, 0, grid_w, top_h, 'BAD APPLE!!', 'MAX', scale=3, pad_x=10)
        boxes, _, _ = draw_filmstrip_rows(
            canvas, framed_bitmaps, cols, rows, frame_w, frame_h, y_start=top_h + 2, x_start=0, rail_h=4, strip_gap=2
        )
        drc_added += draw_banner_box(
            canvas, 0, top_h + 2 + strips_total_h + 2, grid_w, grid_h,
            'GF180 12KHZ  SHADOW1229', 'ART BY MAX  TTGF26F', scale=1, pad_x=8
        )
        verify_no_diagonals(canvas)

        rects = bitmap_to_rects(canvas, pitch_nm)
        art_w_nm = grid_w * pitch_nm
        art_h_nm = grid_h * pitch_nm
        x_off_nm, y_off_nm = center_origin_nm(tile, art_w_nm, art_h_nm)
        m4 = LAYER_PRESETS['Metal4']
        return {
            'pitch_nm': pitch_nm,
            'frame_w': frame_w,
            'frame_h': frame_h,
            'cols': cols,
            'rows': rows,
            'grid_w_px': grid_w,
            'grid_h_px': grid_h,
            'art_w_nm': art_w_nm,
            'art_h_nm': art_h_nm,
            'x_off_nm': x_off_nm,
            'y_off_nm': y_off_nm,
            'layer_infos': [m4],
            'layer_rects': [(m4['gds'], rects)],
            'layer_obs': [(m4['lef_name'], [(0, 0, art_w_nm, art_h_nm)])],
            'layer_meta': [{
                'layer_name': m4['lef_name'],
                'layer': m4['gds'][0],
                'datatype': m4['gds'][1],
                'n_frames': total_frames,
                'drc_pixels_added': drc_added,
                'polygon_count': len(rects),
                'frame_boxes': boxes,
                'frame_order': list(range(total_frames)),
            }],
            'inner_frames': inner_frames,
            'total_video_frames': total_video_frames,
            'frame_indices': frame_indices,
            'total_drc_added': drc_added,
            'layout_style': 'filmstrip',
        }

    if preset == 'hires64':
        pitch_nm = 560
        frame_w, frame_h = 64, 48
        cols, rows = 8, 4
        total_frames = cols * rows
        raw_frames, total_video_frames, frame_indices = extract_frames(
            video_path, frame_w, frame_h, total_frames, threshold, smart_active=True
        )
        framed_bitmaps = []
        inner_frames = []
        drc_added = 0
        for f in raw_frames:
            fb, fixed_inner, added = fix_frame_diagonals(f, frame_w, frame_h)
            framed_bitmaps.append(fb)
            inner_frames.append(fixed_inner)
            drc_added += added

        grid_w = cols * (frame_w + 3) - 1
        top_h = 31
        bot_h = 20
        frames_h = rows * (frame_h + 3) - 1
        grid_h = top_h + 4 + frames_h + 4 + bot_h
        canvas = [[0] * grid_w for _ in range(grid_h)]

        drc_added += draw_banner_box(canvas, 0, 0, grid_w, top_h, 'BAD APPLE!!', 'MAX', scale=3, pad_x=14)
        boxes = draw_framed_grid(canvas, framed_bitmaps, cols, rows, frame_w, frame_h, 0, top_h + 4)
        drc_added += draw_banner_box(
            canvas, 0, top_h + 4 + frames_h + 4, grid_w, grid_h,
            'GF180 12KHZ', 'MAX / TTGF26F', scale=2, pad_x=12
        )
        verify_no_diagonals(canvas)

        rects = bitmap_to_rects(canvas, pitch_nm)
        art_w_nm = grid_w * pitch_nm
        art_h_nm = grid_h * pitch_nm
        x_off_nm, y_off_nm = center_origin_nm(tile, art_w_nm, art_h_nm)
        m4 = LAYER_PRESETS['Metal4']
        return {
            'pitch_nm': pitch_nm,
            'frame_w': frame_w,
            'frame_h': frame_h,
            'cols': cols,
            'rows': rows,
            'grid_w_px': grid_w,
            'grid_h_px': grid_h,
            'art_w_nm': art_w_nm,
            'art_h_nm': art_h_nm,
            'x_off_nm': x_off_nm,
            'y_off_nm': y_off_nm,
            'layer_infos': [m4],
            'layer_rects': [(m4['gds'], rects)],
            'layer_obs': [(m4['lef_name'], [(0, 0, art_w_nm, art_h_nm)])],
            'layer_meta': [{
                'layer_name': m4['lef_name'],
                'layer': m4['gds'][0],
                'datatype': m4['gds'][1],
                'n_frames': total_frames,
                'drc_pixels_added': drc_added,
                'polygon_count': len(rects),
                'frame_boxes': boxes,
                'frame_order': list(range(total_frames)),
            }],
            'inner_frames': inner_frames,
            'total_video_frames': total_video_frames,
            'frame_indices': frame_indices,
            'total_drc_added': drc_added,
            'layout_style': 'hires64',
        }

    if preset == 'dense40':
        pitch_nm = 400
        frame_w, frame_h = 32, 24
        cols, rows = 23, 9
        total_frames = cols * rows
        if frames_override is None:
            raw_frames, total_video_frames, frame_indices = extract_frames(
                video_path, frame_w, frame_h, total_frames, threshold, smart_active=True
            )
        else:
            raw_frames = resample_frames(frames_override, total_frames)
            total_video_frames = len(frames_override)
            frame_indices = resample_indices(len(frames_override), total_frames)
        framed_bitmaps = []
        inner_frames = []
        drc_added = 0
        for f in raw_frames:
            fb, fixed_inner, added = fix_frame_diagonals(f, frame_w, frame_h)
            framed_bitmaps.append(fb)
            inner_frames.append(fixed_inner)
            drc_added += added

        grid_w = 2 * 2 + cols * frame_w + (cols - 1) * 2
        top_h = 34
        bot_h = 18
        strip_h = frame_h + 8
        strips_total_h = rows * strip_h + (rows - 1) * 2
        grid_h = top_h + 2 + strips_total_h + 2 + bot_h
        canvas = [[0] * grid_w for _ in range(grid_h)]

        drc_added += draw_banner_box(canvas, 0, 0, grid_w, top_h, 'BAD APPLE!!', 'MAX', scale=4, pad_x=16)
        boxes, _, _ = draw_filmstrip_rows(
            canvas, framed_bitmaps, cols, rows, frame_w, frame_h, y_start=top_h + 2, x_start=0, rail_h=4, strip_gap=2
        )
        drc_added += draw_banner_box(
            canvas, 0, top_h + 2 + strips_total_h + 2, grid_w, grid_h,
            'GF180 12KHZ  SHADOW1229', 'ART BY MAX  TTGF26F', scale=2, pad_x=14
        )
        verify_no_diagonals(canvas)

        rects = bitmap_to_rects(canvas, pitch_nm)
        art_w_nm = grid_w * pitch_nm
        art_h_nm = grid_h * pitch_nm
        x_off_nm, y_off_nm = center_origin_nm(tile, art_w_nm, art_h_nm)
        m4 = LAYER_PRESETS['Metal4']
        return {
            'pitch_nm': pitch_nm,
            'frame_w': frame_w,
            'frame_h': frame_h,
            'cols': cols,
            'rows': rows,
            'grid_w_px': grid_w,
            'grid_h_px': grid_h,
            'art_w_nm': art_w_nm,
            'art_h_nm': art_h_nm,
            'x_off_nm': x_off_nm,
            'y_off_nm': y_off_nm,
            'layer_infos': [m4],
            'layer_rects': [(m4['gds'], rects)],
            'layer_obs': [(m4['lef_name'], [(0, 0, art_w_nm, art_h_nm)])],
            'layer_meta': [{
                'layer_name': m4['lef_name'],
                'layer': m4['gds'][0],
                'datatype': m4['gds'][1],
                'n_frames': total_frames,
                'drc_pixels_added': drc_added,
                'polygon_count': len(rects),
                'frame_boxes': boxes,
                'frame_order': list(range(total_frames)),
            }],
            'inner_frames': inner_frames,
            'total_video_frames': total_video_frames,
            'frame_indices': frame_indices,
            'total_drc_added': drc_added,
            'layout_style': 'dense40',
        }

    if preset == 'm3m4_split':
        pitch_nm = 560
        frame_w, frame_h = 32, 24
        m4_cols, m4_rows = 16, 9
        m3_cols, m3_rows = 10, 9
        m4_count = m4_cols * m4_rows
        m3_count = m3_cols * m3_rows
        total_frames = m4_count + m3_count

        if frames_override is None:
            raw_frames, total_video_frames, frame_indices = extract_frames(
                video_path, frame_w, frame_h, total_frames, threshold, smart_active=True
            )
        else:
            raw_frames = resample_frames(frames_override, total_frames)
            total_video_frames = len(frames_override)
            frame_indices = resample_indices(len(frames_override), total_frames)
        # Distribute chronological frames across M4 (144) and M3 (90) proportionally
        m4_order = []
        m3_order = []
        m4_next = 0
        m3_next = 0
        for t in range(total_frames):
            if m3_next < m3_count and (m3_next + 0.5) / m3_count < (m4_next + 0.5) / m4_count:
                m3_order.append(t)
                m3_next += 1
            else:
                m4_order.append(t)
                m4_next += 1

        inner_frames = [None] * total_frames
        m4_framed = []
        m4_drc = 0
        for t in m4_order:
            fb, fixed_inner, added = fix_frame_diagonals(raw_frames[t], frame_w, frame_h)
            m4_framed.append(fb)
            inner_frames[t] = fixed_inner
            m4_drc += added

        m3_framed = []
        m3_drc = 0
        for t in m3_order:
            fb, fixed_inner, added = fix_frame_diagonals(raw_frames[t], frame_w, frame_h)
            m3_framed.append(fb)
            inner_frames[t] = fixed_inner
            m3_drc += added

        grid_w = m4_cols * (frame_w + 3) - 1
        top_h = 25
        frames_h = m4_rows * (frame_h + 3) - 1
        grid_h = top_h + 2 + frames_h

        canvas_m4 = [[0] * grid_w for _ in range(grid_h)]
        m4_drc += draw_banner_box(canvas_m4, 0, 0, grid_w, top_h, 'BAD APPLE!!', 'MAX  GF180', scale=3, pad_x=10)
        m4_boxes = draw_framed_grid(canvas_m4, m4_framed, m4_cols, m4_rows, frame_w, frame_h, 0, top_h + 2)
        verify_no_diagonals(canvas_m4)

        canvas_m3 = [[0] * grid_w for _ in range(grid_h)]
        m3_boxes = draw_framed_grid(canvas_m3, m3_framed, m3_cols, m3_rows, frame_w, frame_h, 0, top_h + 2)
        verify_no_diagonals(canvas_m3)

        rects_m4 = bitmap_to_rects(canvas_m4, pitch_nm)
        rects_m3 = bitmap_to_rects(canvas_m3, pitch_nm)

        art_w_nm = grid_w * pitch_nm
        art_h_nm = grid_h * pitch_nm
        x_off_nm, y_off_nm = center_origin_nm(tile, art_w_nm, art_h_nm)

        m3_w_px = m3_cols * (frame_w + 3) - 1
        # Keep 1.12 um (2 px) OBS halo on right and top of Metal3 art inside macro bounds
        m3_obs_w_nm = min(art_w_nm, (m3_w_px + 2) * pitch_nm)
        m3_obs_h_nm = min(art_h_nm, (frames_h + 2) * pitch_nm)

        m4 = LAYER_PRESETS['Metal4']
        m3 = LAYER_PRESETS['Metal3']
        return {
            'pitch_nm': pitch_nm,
            'frame_w': frame_w,
            'frame_h': frame_h,
            'cols': m4_cols,
            'rows': m4_rows,
            'grid_w_px': grid_w,
            'grid_h_px': grid_h,
            'art_w_nm': art_w_nm,
            'art_h_nm': art_h_nm,
            'x_off_nm': x_off_nm,
            'y_off_nm': y_off_nm,
            'layer_infos': [m4, m3],
            'layer_rects': [(m4['gds'], rects_m4), (m3['gds'], rects_m3)],
            'layer_obs': [
                (m4['lef_name'], [(0, 0, art_w_nm, art_h_nm)]),
                (m3['lef_name'], [(0, 0, m3_obs_w_nm, m3_obs_h_nm)]),
            ],
            'layer_meta': [
                {
                    'layer_name': m4['lef_name'],
                    'layer': m4['gds'][0],
                    'datatype': m4['gds'][1],
                    'n_frames': m4_count,
                    'drc_pixels_added': m4_drc,
                    'polygon_count': len(rects_m4),
                    'frame_boxes': m4_boxes,
                    'frame_order': m4_order,
                },
                {
                    'layer_name': m3['lef_name'],
                    'layer': m3['gds'][0],
                    'datatype': m3['gds'][1],
                    'n_frames': m3_count,
                    'drc_pixels_added': m3_drc,
                    'polygon_count': len(rects_m3),
                    'frame_boxes': m3_boxes,
                    'frame_order': m3_order,
                    'obs_rect_um': [0.0, 0.0, m3_obs_w_nm / 1000.0, m3_obs_h_nm / 1000.0],
                },
            ],
            'inner_frames': inner_frames,
            'total_video_frames': total_video_frames,
            'frame_indices': frame_indices,
            'total_drc_added': m4_drc + m3_drc,
            'layout_style': 'm3m4_split',
            'pl_soft_obstructions': [[3.36, 3.92, 224.0, 148.0]],
        }

    raise ValueError(f'Unknown preset: {preset}')


def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description='Generate Bad Apple!! silicon art macro for GF180')
    parser.add_argument('--preset', choices=['grid', 'filmstrip', 'hires64', 'dense40', 'm3m4_split'], default='grid')
    parser.add_argument('--tile', choices=['1x1', '1x2', '2x2', '4x6'], default='1x1')
    parser.add_argument('--res', default='32x24')
    parser.add_argument('--pitch', type=float, default=None)
    parser.add_argument('--layers', default='46/0')
    parser.add_argument('--layer', default=None)
    parser.add_argument('--threshold', type=int, default=128)
    parser.add_argument('--video', default=os.path.join(repo_root, 'tools', 'media', 'bad_apple.mp4'))
    parser.add_argument(
        '--frames-from', default=None, metavar='NPZ',
        help='use frames from an .npz bool array of shape (N, 24, 32) instead of the video '
             '(dense40 and m3m4_split; N is resampled evenly to the grid frame count)'
    )
    parser.add_argument('--gds', default=os.path.join(repo_root, 'macros', f'{CELL_NAME}.gds'))
    parser.add_argument('--lef', default=os.path.join(repo_root, 'macros', f'{CELL_NAME}.lef'))
    parser.add_argument('--verilog', default=os.path.join(repo_root, 'src', f'{CELL_NAME}.v'))
    parser.add_argument('--meta-dir', default=os.path.join(repo_root, 'tools', 'out'))
    parser.add_argument('--meta-prefix', default='source_frames')
    parser.add_argument('--write-sidecar-json', action='store_true')
    parser.add_argument('--capacity-only', action='store_true')
    args = parser.parse_args()

    duration_s = probe_duration_s(args.video) if os.path.exists(args.video) else VIDEO_DURATION_FALLBACK_S
    sidecar_json = os.path.splitext(args.gds)[0] + '.json' if args.write_sidecar_json else None

    frames_override = None
    if args.frames_from:
        if args.preset == 'grid':
            parser.error('--frames-from requires --preset dense40 or m3m4_split')
        try:
            frames_override = load_npz_frames(args.frames_from, 32, 24)
        except (OSError, ValueError) as exc:
            print(f'error: {exc}', file=sys.stderr)
            sys.exit(1)

    if args.preset != 'grid':
        if frames_override is None and not os.path.exists(args.video):
            print(f'Video not found: {args.video} (run tools/fetch.sh first)', file=sys.stderr)
            sys.exit(1)
        res = build_preset(args.preset, args.tile, args.video, args.threshold, frames_override=frames_override)
        gds_bytes = write_gds(args.gds, CELL_NAME, res['art_w_nm'], res['art_h_nm'], res['layer_rects'])
        write_lef(args.lef, CELL_NAME, res['art_w_nm'], res['art_h_nm'], res['layer_obs'])
        if args.verilog:
            write_verilog_blackbox(args.verilog, CELL_NAME)

        primary = res['layer_infos'][0]
        total_frames = len(res['inner_frames'])
        total_polygons = sum(lm['polygon_count'] for lm in res['layer_meta'])
        eff_fps = total_frames / duration_s
        meta = {
            'cell_name': CELL_NAME,
            'preset': args.preset,
            'layout_style': res['layout_style'],
            'tile': args.tile,
            'layer_name': primary['lef_name'],
            'layer': primary['gds'][0],
            'datatype': primary['gds'][1],
            'n_layers': len(res['layer_infos']),
            'layers': res['layer_meta'],
            'pr_boundary_layer': PR_BOUNDARY_LAYER[0],
            'pr_boundary_datatype': PR_BOUNDARY_LAYER[1],
            'frame_w': res['frame_w'],
            'frame_h': res['frame_h'],
            'pitch_nm': res['pitch_nm'],
            'cols': res['cols'],
            'rows': res['rows'],
            'n_frames': total_frames,
            'grid_w_px': res['grid_w_px'],
            'grid_h_px': res['grid_h_px'],
            'art_w_nm': res['art_w_nm'],
            'art_h_nm': res['art_h_nm'],
            'origin_nm': [res['x_off_nm'], res['y_off_nm']],
            'threshold': args.threshold,
            'video_duration_s': duration_s,
            'total_video_frames': res['total_video_frames'],
            'eff_fps': eff_fps,
            'drc_pixels_added': res['total_drc_added'],
            'polygon_count': total_polygons,
            'gds_bytes': gds_bytes,
            'frame_indices': res['frame_indices'],
        }
        if args.frames_from:
            meta['frames_from'] = args.frames_from
        if 'pl_soft_obstructions' in res:
            meta['pl_soft_obstructions'] = res['pl_soft_obstructions']

        write_source_frames(args.meta_dir, args.meta_prefix, meta, res['inner_frames'], sidecar_json=sidecar_json)
        print(
            f'Generated {CELL_NAME} (preset={args.preset}): res={res["frame_w"]}x{res["frame_h"]} '
            f'pitch={res["pitch_nm"] / 1000.0:.3f}um frames={total_frames} eff_fps={eff_fps:.3f} '
            f'size={res["art_w_nm"] / 1000.0:.3f}x{res["art_h_nm"] / 1000.0:.3f}um '
            f'origin=({res["x_off_nm"] / 1000.0:.3f},{res["y_off_nm"] / 1000.0:.3f})um '
            f'drc_fixed_px={res["total_drc_added"]} polygons={total_polygons} gds_bytes={gds_bytes}'
        )
        return

    layers_spec = args.layer if args.layer is not None else args.layers
    layer_infos = parse_layers(layers_spec)
    frame_w, frame_h = parse_res(args.res)

    if args.pitch is None:
        default_pitch_um = max(info['min_width_um'] + info['min_space_um'] for info in layer_infos)
        pitch_nm = round_up_grid_nm(default_pitch_um)
    else:
        pitch_nm = round_up_grid_nm(args.pitch)

    for info in layer_infos:
        min_w_nm = int(round(info['min_width_um'] * 1000.0))
        min_s_nm = int(round(info['min_space_um'] * 1000.0))
        if pitch_nm < max(min_w_nm, min_s_nm):
            lay_label = info['lef_name']
            raise ValueError(
                f'Pitch {pitch_nm} nm violates {lay_label} min width/spacing ({min_w_nm}/{min_s_nm} nm)'
            )

    grid = compute_grid(args.tile, frame_w, frame_h, pitch_nm)
    n_layers = len(layer_infos)
    frames_per_layer = grid['n_frames']
    total_frames = frames_per_layer * n_layers
    eff_fps = total_frames / duration_s

    layer_labels = [f"{i['lef_name']}({i['gds'][0]}/{i['gds'][1]})" for i in layer_infos]
    layers_desc = ','.join(layer_labels)
    cols = grid['cols']
    rows = grid['rows']
    art_w_um = grid['art_w_nm'] / 1000.0
    art_h_um = grid['art_h_nm'] / 1000.0
    x_off_um = grid['x_off_nm'] / 1000.0
    y_off_um = grid['y_off_nm'] / 1000.0

    if args.capacity_only:
        print(
            f'tile={args.tile} layers={layers_desc} n_layers={n_layers} '
            f'pitch={pitch_nm / 1000.0:.3f}um grid={cols}x{rows} '
            f'frames_per_layer={frames_per_layer} frames={total_frames} eff_fps={eff_fps:.3f} '
            f'art_size={art_w_um:.3f}x{art_h_um:.3f}um '
            f'origin=({x_off_um:.3f},{y_off_um:.3f})um'
        )
        return

    if not os.path.exists(args.video):
        print(f'Video not found: {args.video} (run tools/fetch.sh first)', file=sys.stderr)
        sys.exit(1)

    raw_frames, total_video_frames, frame_indices = extract_frames(
        args.video, frame_w, frame_h, total_frames, args.threshold
    )

    layer_rects = []
    layer_obs = []
    layer_meta = []
    inner_frames = [None] * total_frames
    total_drc_added = 0
    total_polygons = 0

    for li, info in enumerate(layer_infos):
        layer_raw = raw_frames[li::n_layers]
        framed_bitmaps = []
        layer_drc_added = 0
        for pos_in_layer, f in enumerate(layer_raw):
            fb, fixed_inner, added = fix_frame_diagonals(f, frame_w, frame_h)
            framed_bitmaps.append(fb)
            inner_frames[pos_in_layer * n_layers + li] = fixed_inner
            layer_drc_added += added

        canvas = assemble_grid(framed_bitmaps, grid['cols'], grid['rows'], frame_w, frame_h)
        rects = bitmap_to_rects(canvas, pitch_nm)
        layer_rects.append((info['gds'], rects))
        layer_obs.append((info['lef_name'], [(0, 0, grid['art_w_nm'], grid['art_h_nm'])]))
        total_drc_added += layer_drc_added
        total_polygons += len(rects)
        layer_meta.append({
            'layer_name': info['lef_name'],
            'layer': info['gds'][0],
            'datatype': info['gds'][1],
            'n_frames': frames_per_layer,
            'drc_pixels_added': layer_drc_added,
            'polygon_count': len(rects),
        })

    gds_bytes = write_gds(args.gds, CELL_NAME, grid['art_w_nm'], grid['art_h_nm'], layer_rects)
    write_lef(args.lef, CELL_NAME, grid['art_w_nm'], grid['art_h_nm'], layer_obs)
    if args.verilog:
        write_verilog_blackbox(args.verilog, CELL_NAME)

    primary = layer_infos[0]
    meta = {
        'cell_name': CELL_NAME,
        'tile': args.tile,
        'layer_name': primary['lef_name'],
        'layer': primary['gds'][0],
        'datatype': primary['gds'][1],
        'n_layers': n_layers,
        'layers': layer_meta,
        'pr_boundary_layer': PR_BOUNDARY_LAYER[0],
        'pr_boundary_datatype': PR_BOUNDARY_LAYER[1],
        'frame_w': frame_w,
        'frame_h': frame_h,
        'pitch_nm': pitch_nm,
        'cols': grid['cols'],
        'rows': grid['rows'],
        'frames_per_layer': frames_per_layer,
        'n_frames': total_frames,
        'grid_w_px': grid['grid_w_px'],
        'grid_h_px': grid['grid_h_px'],
        'art_w_nm': grid['art_w_nm'],
        'art_h_nm': grid['art_h_nm'],
        'origin_nm': [grid['x_off_nm'], grid['y_off_nm']],
        'threshold': args.threshold,
        'video_duration_s': duration_s,
        'total_video_frames': total_video_frames,
        'eff_fps': eff_fps,
        'drc_pixels_added': total_drc_added,
        'polygon_count': total_polygons,
        'gds_bytes': gds_bytes,
        'frame_indices': frame_indices,
    }
    write_source_frames(args.meta_dir, args.meta_prefix, meta, inner_frames, sidecar_json=sidecar_json)

    print(
        f'Generated {CELL_NAME}: tile={args.tile} layers={layers_desc} '
        f'pitch={pitch_nm / 1000.0:.3f}um grid={cols}x{rows} '
        f'frames={total_frames} ({frames_per_layer}/layer) '
        f'eff_fps={eff_fps:.3f} size={art_w_um:.3f}x{art_h_um:.3f}um '
        f'origin=({x_off_um:.3f},{y_off_um:.3f})um '
        f'drc_fixed_px={total_drc_added} polygons={total_polygons} gds_bytes={gds_bytes}'
    )


if __name__ == '__main__':
    main()
