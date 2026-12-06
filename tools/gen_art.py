#!/usr/bin/env python3
# Generate Bad Apple!! silicon art macro (GDS, LEF, Verilog blackbox) for Tiny Tapeout GF180 (gf180mcuD).

import argparse
import json
import math
import os
import struct
import subprocess
import sys

# Tile die sizes in um from TinyTapeout/tt-support-tools tech/gf180mcuD/tile_sizes.yaml
TILE_SIZES_UM = {
    '1x1': (346.64, 160.72),
    '1x2': (346.64, 325.36),
    '2x2': (711.20, 325.36),
    '4x6': (1440.32, 1148.56),
}

# Usable-area margins in um for gf180mcuD:
# Left/right reserve space for core margin (3.36 um) + vertical Metal4 PDN stripe pair (4.90 um) + clearance.
# Bottom clears core margin (3.92 um); top clears top-edge Metal4 IO pins (y = H - 1.0 .. H).
MARGIN_LEFT_UM = 12.50
MARGIN_RIGHT_UM = 12.50
MARGIN_BOTTOM_UM = 4.50
MARGIN_TOP_UM = 5.50

# GF180MCU (gf180mcuD) layer info from wafer-space/gf180mcu:
#   gf180mcuD/libs.tech/klayout/tech/gf180mcu.map
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/metal4.drc (M4.1=0.28, M4.2a=0.28, M4.2b=0.30, M4.3=0.1444)
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/metaltop.drc (11K: MT.1=0.44, MT.2a=0.46, MT.2b=0.60, MT.4=0.5625)
PR_BOUNDARY_LAYER = (0, 0)
GRID_NM = 5

LAYER_PRESETS = {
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


def round_up_grid_nm(val_um):
    nm = int(math.ceil(val_um * 1000.0 - 1e-9))
    rem = nm % GRID_NM
    if rem != 0:
        nm += GRID_NM - rem
    return nm


def parse_layer(spec):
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


def parse_res(res_str):
    parts = res_str.lower().split('x')
    if len(parts) != 2:
        raise ValueError(f'Invalid resolution: {res_str}')
    w = int(parts[0])
    h = int(parts[1])
    if w <= 0 or h <= 0:
        raise ValueError(f'Resolution must be positive: {res_str}')
    return w, h


def compute_grid(tile, frame_w, frame_h, pitch_nm):
    die_w_um, die_h_um = TILE_SIZES_UM[tile]
    usable_w_nm = int(round((die_w_um - MARGIN_LEFT_UM - MARGIN_RIGHT_UM) * 1000.0))
    usable_h_nm = int(round((die_h_um - MARGIN_BOTTOM_UM - MARGIN_TOP_UM) * 1000.0))

    # Each framed cell is (frame_w + 2) x (frame_h + 2) with 1-px gutter between frames.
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

    # Snap placement origin to 5 nm grid: centered horizontally, anchored at bottom margin.
    die_w_nm = int(round(die_w_um * 1000.0))
    die_h_nm = int(round(die_h_um * 1000.0))
    x_off_nm = ((die_w_nm - art_w_nm) // 2 // GRID_NM) * GRID_NM
    y_min_nm = int(round(MARGIN_BOTTOM_UM * 1000.0))
    y_max_nm = die_h_nm - int(round(MARGIN_TOP_UM * 1000.0)) - art_h_nm
    y_off_nm = ((y_min_nm + y_max_nm) // 2 // GRID_NM) * GRID_NM
    if y_off_nm < y_min_nm:
        y_off_nm = y_min_nm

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


def extract_frames(video_path, frame_w, frame_h, n_frames, threshold):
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

    indices = []
    if n_frames == 1:
        indices.append(0)
    else:
        for i in range(n_frames):
            idx = int(round(i * (total_frames - 1) / (n_frames - 1)))
            indices.append(idx)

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


def fix_frame_diagonals(frame, frame_w, frame_h):
    # Embed frame inside its 1-pixel solid black outline (frame_h + 2) x (frame_w + 2),
    # then resolve all 2x2 diagonal-only contacts by adding one black pixel.
    fh = frame_h + 2
    fw = frame_w + 2
    buf = [[1] * fw]
    for y in range(frame_h):
        buf.append([1] + list(frame[y]) + [1])
    buf.append([1] * fw)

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

    fixed_inner = [buf[y + 1][1:fw - 1] for y in range(frame_h)]
    return buf, fixed_inner, added


def assemble_grid(framed_bitmaps, cols, rows, frame_w, frame_h):
    stride_x = frame_w + 3
    stride_y = frame_h + 3
    grid_w = cols * stride_x - 1
    grid_h = rows * stride_y - 1
    canvas = [[0] * grid_w for _ in range(grid_h)]

    idx = 0
    for gr in range(rows):
        oy = gr * stride_y
        for gc in range(cols):
            ox = gc * stride_x
            fb = framed_bitmaps[idx]
            for y in range(frame_h + 2):
                canvas[oy + y][ox:ox + frame_w + 2] = fb[y]
            idx += 1

    # Sanity check: full grid must have 0 diagonal contacts.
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

    return canvas


def bitmap_to_rects(canvas, pitch_nm):
    # Merge horizontal runs into rectangles, then merge vertically identical horizontal spans.
    # Coordinates are in nm with GDS +Y pointing up (image row 0 at top).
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
            # Image rows [y_start, y_end) map to GDS Y [grid_h - y_end, grid_h - y_start)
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


def write_gds(path, cell_name, pr_w_nm, pr_h_nm, art_layer, rects):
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

    lay, dt = art_layer
    for x0, y0, x1, y1 in rects:
        chunks.append(gds_rect_boundary(lay, dt, x0, y0, x1, y1))

    chunks.append(gds_record(0x07, 0x00))
    chunks.append(gds_record(0x04, 0x00))

    data = b''.join(chunks)
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)


def write_lef(path, cell_name, width_nm, height_nm, lef_layer_name):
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
        f'    LAYER {lef_layer_name} ;',
        f'      RECT 0.000 0.000 {w_um:.3f} {h_um:.3f} ;',
        '  END',
        f'END {cell_name}',
        'END LIBRARY',
    ]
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


def write_source_frames(meta_dir, meta, inner_frames):
    os.makedirs(meta_dir, exist_ok=True)
    meta_path = os.path.join(meta_dir, 'source_frames.json')
    bin_path = os.path.join(meta_dir, 'source_frames.bin')

    with open(meta_path, 'w') as f:
        json.dump(meta, f, indent=2)
        f.write('\n')

    buf = bytearray()
    for frame in inner_frames:
        for row in frame:
            buf.extend(row)
    with open(bin_path, 'wb') as f:
        f.write(buf)


def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description='Generate Bad Apple!! silicon art macro for GF180')
    parser.add_argument('--tile', choices=['1x1', '1x2', '2x2', '4x6'], default='1x1')
    parser.add_argument('--res', default='32x24')
    parser.add_argument('--pitch', type=float, default=None, help='Pixel pitch in um (default: width + spacing on 5 nm grid)')
    parser.add_argument('--layer', default='Metal4', help='Art layer name or GDS L/D (default: Metal4 = 46/0)')
    parser.add_argument('--threshold', type=int, default=128)
    parser.add_argument('--video', default=os.path.join(repo_root, 'tools', 'media', 'bad_apple.mp4'))
    parser.add_argument('--gds', default=os.path.join(repo_root, 'macros', f'{CELL_NAME}.gds'))
    parser.add_argument('--lef', default=os.path.join(repo_root, 'macros', f'{CELL_NAME}.lef'))
    parser.add_argument('--verilog', default=os.path.join(repo_root, 'src', f'{CELL_NAME}.v'))
    parser.add_argument('--meta-dir', default=os.path.join(repo_root, 'tools', 'out'))
    parser.add_argument('--capacity-only', action='store_true')
    args = parser.parse_args()

    layer_info = parse_layer(args.layer)
    frame_w, frame_h = parse_res(args.res)

    if args.pitch is None:
        default_pitch_um = layer_info['min_width_um'] + layer_info['min_space_um']
        pitch_nm = round_up_grid_nm(default_pitch_um)
    else:
        pitch_nm = round_up_grid_nm(args.pitch)

    min_w_nm = int(round(layer_info['min_width_um'] * 1000.0))
    min_s_nm = int(round(layer_info['min_space_um'] * 1000.0))
    if pitch_nm < max(min_w_nm, min_s_nm):
        raise ValueError(f'Pitch {pitch_nm} nm violates layer min width/spacing ({min_w_nm}/{min_s_nm} nm)')

    grid = compute_grid(args.tile, frame_w, frame_h, pitch_nm)
    duration_s = probe_duration_s(args.video) if os.path.exists(args.video) else VIDEO_DURATION_FALLBACK_S
    eff_fps = grid['n_frames'] / duration_s

    lay_name = layer_info['lef_name']
    gds_l, gds_d = layer_info['gds']
    cols = grid['cols']
    rows = grid['rows']
    n_frames = grid['n_frames']
    art_w_um = grid['art_w_nm'] / 1000.0
    art_h_um = grid['art_h_nm'] / 1000.0
    x_off_um = grid['x_off_nm'] / 1000.0
    y_off_um = grid['y_off_nm'] / 1000.0

    if args.capacity_only:
        print(
            f'tile={args.tile} layer={lay_name}({gds_l}/{gds_d}) '
            f'pitch={pitch_nm / 1000.0:.3f}um grid={cols}x{rows} '
            f'frames={n_frames} eff_fps={eff_fps:.3f} '
            f'art_size={art_w_um:.3f}x{art_h_um:.3f}um '
            f'origin=({x_off_um:.3f},{y_off_um:.3f})um'
        )
        return

    if not os.path.exists(args.video):
        print(f'Video not found: {args.video} (run tools/fetch.sh first)', file=sys.stderr)
        sys.exit(1)

    raw_frames, total_video_frames, frame_indices = extract_frames(
        args.video, frame_w, frame_h, grid['n_frames'], args.threshold
    )

    framed_bitmaps = []
    inner_frames = []
    total_drc_added = 0
    for f in raw_frames:
        fb, fixed_inner, added = fix_frame_diagonals(f, frame_w, frame_h)
        framed_bitmaps.append(fb)
        inner_frames.append(fixed_inner)
        total_drc_added += added

    canvas = assemble_grid(framed_bitmaps, grid['cols'], grid['rows'], frame_w, frame_h)
    rects = bitmap_to_rects(canvas, pitch_nm)

    gds_bytes = write_gds(
        args.gds,
        CELL_NAME,
        grid['art_w_nm'],
        grid['art_h_nm'],
        layer_info['gds'],
        rects,
    )
    write_lef(args.lef, CELL_NAME, grid['art_w_nm'], grid['art_h_nm'], layer_info['lef_name'])
    write_verilog_blackbox(args.verilog, CELL_NAME)

    meta = {
        'cell_name': CELL_NAME,
        'tile': args.tile,
        'layer_name': layer_info['lef_name'],
        'layer': layer_info['gds'][0],
        'datatype': layer_info['gds'][1],
        'pr_boundary_layer': PR_BOUNDARY_LAYER[0],
        'pr_boundary_datatype': PR_BOUNDARY_LAYER[1],
        'frame_w': frame_w,
        'frame_h': frame_h,
        'pitch_nm': pitch_nm,
        'cols': grid['cols'],
        'rows': grid['rows'],
        'n_frames': grid['n_frames'],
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
        'polygon_count': len(rects),
        'gds_bytes': gds_bytes,
        'frame_indices': frame_indices,
    }
    write_source_frames(args.meta_dir, meta, inner_frames)

    print(
        f'Generated {CELL_NAME}: tile={args.tile} layer={lay_name}({gds_l}/{gds_d}) '
        f'pitch={pitch_nm / 1000.0:.3f}um grid={cols}x{rows} frames={n_frames} '
        f'eff_fps={eff_fps:.3f} size={art_w_um:.3f}x{art_h_um:.3f}um '
        f'origin=({x_off_um:.3f},{y_off_um:.3f})um '
        f'drc_fixed_px={total_drc_added} polygons={len(rects)} gds_bytes={gds_bytes}'
    )


if __name__ == '__main__':
    main()
