#!/usr/bin/env python3
# Read back Bad Apple!! art GDS, rebuild every frame from art-layer polygons,
# verify pixel-exact match against source frames, and export whole-tile PNG,
# contact sheet PNG, and animated GIF.

import argparse
import json
import os
import struct
import subprocess
import sys
import zlib

TILE_SIZES_UM = {
    '1x1': (346.64, 160.72),
    '1x2': (346.64, 325.36),
    '2x2': (711.20, 325.36),
    '4x6': (1440.32, 1148.56),
}


def decode_gds_real8(raw):
    if raw == b'\x00' * 8:
        return 0.0
    first = raw[0]
    sign = -1.0 if (first & 0x80) else 1.0
    exp16 = (first & 0x7F) - 64
    mant = int.from_bytes(raw[1:8], 'big')
    return sign * (mant / float(1 << 56)) * (16.0 ** exp16)


def read_gds(path):
    with open(path, 'rb') as f:
        data = f.read()

    pos = 0
    n = len(data)
    units = None
    cells = {}
    cur_cell = None
    in_boundary = False
    cur_layer = None
    cur_dt = None
    cur_xy = None

    while pos < n:
        if pos + 4 > n:
            raise ValueError('Truncated GDS record header')
        rec_len, rec_type, _ = struct.unpack_from('>HBB', data, pos)
        if rec_len < 4 or pos + rec_len > n:
            raise ValueError(f'Invalid GDS record length {rec_len} at {pos}')
        payload = data[pos + 4:pos + rec_len]
        pos += rec_len

        if rec_type == 0x03:
            units = (decode_gds_real8(payload[0:8]), decode_gds_real8(payload[8:16]))
        elif rec_type == 0x06:
            cur_cell = payload.rstrip(b'\x00').decode('ascii')
            cells[cur_cell] = []
        elif rec_type == 0x07:
            cur_cell = None
        elif rec_type == 0x08:
            in_boundary = True
            cur_layer = 0
            cur_dt = 0
            cur_xy = []
        elif rec_type == 0x0D and in_boundary:
            cur_layer = struct.unpack('>h', payload)[0]
        elif rec_type == 0x0E and in_boundary:
            cur_dt = struct.unpack('>h', payload)[0]
        elif rec_type == 0x10 and in_boundary:
            count = len(payload) // 4
            vals = struct.unpack(f'>{count}i', payload)
            cur_xy = [(vals[i], vals[i + 1]) for i in range(0, count, 2)]
        elif rec_type == 0x11:
            if in_boundary and cur_cell is not None:
                cells[cur_cell].append((cur_layer, cur_dt, cur_xy))
            in_boundary = False
            cur_layer = None
            cur_dt = None
            cur_xy = None

    if units is None:
        raise ValueError('Missing UNITS record in GDS')
    return units, cells


def poly_to_rect(pts):
    if len(pts) != 5 or pts[0] != pts[-1]:
        raise ValueError(f'Expected closed 4-vertex rectangle, got {len(pts)} points')
    xs = [p[0] for p in pts[:-1]]
    ys = [p[1] for p in pts[:-1]]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    for x, y in pts[:-1]:
        if x not in (x0, x1) or y not in (y0, y1):
            raise ValueError(f'Non-rectangular polygon vertex ({x}, {y})')
    return x0, y0, x1, y1


def get_meta_layers(meta):
    if 'layers' in meta and meta['layers']:
        return meta['layers']
    lay = meta['layer']
    dt = meta['datatype']
    name = meta.get('layer_name', f'L{lay}_{dt}')
    return [{'layer_name': name, 'layer': lay, 'datatype': dt}]


def layer_sheet_tag(entry):
    name = entry.get('layer_name', '')
    tag_map = {'Metal3': 'm3', 'Metal4': 'm4', 'Metal5': 'm5'}
    if name in tag_map:
        return tag_map[name]
    return f"l{entry['layer']}_{entry['datatype']}"


def rebuild_frames_from_gds(gds_path, meta):
    units, cells = read_gds(gds_path)
    user_per_dbu, meters_per_dbu = units
    dbu_nm = int(round(meters_per_dbu * 1e9))
    if abs(meters_per_dbu * 1e9 - dbu_nm) > 1e-6:
        raise ValueError(f'Unexpected GDS dbu {meters_per_dbu} m')

    cell_name = meta['cell_name']
    if cell_name not in cells:
        raise ValueError(f'Cell {cell_name} not found in {gds_path}')

    layers_spec = get_meta_layers(meta)
    layer_keys = [(entry['layer'], entry['datatype']) for entry in layers_spec]
    pr_layer = (meta['pr_boundary_layer'], meta['pr_boundary_datatype'])
    pitch_nm = meta['pitch_nm']
    grid_w = meta['grid_w_px']
    grid_h = meta['grid_h_px']
    frame_w = meta['frame_w']
    frame_h = meta['frame_h']
    cols = meta['cols']
    rows = meta['rows']

    pr_found = False
    canvases = {k: [[0] * grid_w for _ in range(grid_h)] for k in layer_keys}
    poly_counts = {k: 0 for k in layer_keys}

    for lay, dt, pts in cells[cell_name]:
        x0, y0, x1, y1 = poly_to_rect(pts)
        x0_nm = x0 * dbu_nm
        y0_nm = y0 * dbu_nm
        x1_nm = x1 * dbu_nm
        y1_nm = y1 * dbu_nm

        if (lay, dt) == pr_layer:
            if (x0_nm, y0_nm, x1_nm, y1_nm) == (0, 0, meta['art_w_nm'], meta['art_h_nm']):
                pr_found = True
            continue

        key = (lay, dt)
        if key not in canvases:
            continue

        poly_counts[key] += 1
        if (x0_nm % pitch_nm != 0 or x1_nm % pitch_nm != 0 or
                y0_nm % pitch_nm != 0 or y1_nm % pitch_nm != 0):
            raise ValueError(f'Polygon off pixel grid on {key}: {(x0_nm, y0_nm, x1_nm, y1_nm)}')

        px0 = x0_nm // pitch_nm
        px1 = x1_nm // pitch_nm
        gy0 = grid_h - (y1_nm // pitch_nm)
        gy1 = grid_h - (y0_nm // pitch_nm)

        if px0 < 0 or px1 > grid_w or gy0 < 0 or gy1 > grid_h:
            raise ValueError(f'Polygon out of bounds on {key}: px=({px0},{px1}) gy=({gy0},{gy1})')

        canvas = canvases[key]
        for gy in range(gy0, gy1):
            row = canvas[gy]
            for gx in range(px0, px1):
                row[gx] = 1

    if not pr_found:
        raise ValueError(f'PR boundary {pr_layer} matching macro size not found in {gds_path}')

    per_layer_results = []
    has_explicit_boxes = any('frame_boxes' in e for e in layers_spec)

    if has_explicit_boxes:
        ordered = [None] * meta['n_frames']
        for entry in layers_spec:
            key = (entry['layer'], entry['datatype'])
            canvas = canvases[key]
            layer_frames = []
            boxes = entry.get('frame_boxes', [])
            order = entry.get('frame_order', list(range(len(boxes))))
            for box, t_idx in zip(boxes, order):
                bx, by, bw, bh = box['x'], box['y'], box['w'], box['h']
                inner = [canvas[by + y][bx:bx + bw] for y in range(bh)]
                layer_frames.append(inner)
                ordered[t_idx] = inner
            per_layer_results.append({
                'entry': entry,
                'frames': layer_frames,
                'polygons': poly_counts[key],
                'border_errors': 0,
                'gutter_errors': 0,
                'canvas': canvas,
            })
        return ordered, per_layer_results, user_per_dbu

    stride_x = frame_w + 3
    stride_y = frame_h + 3
    for entry in layers_spec:
        key = (entry['layer'], entry['datatype'])
        canvas = canvases[key]
        layer_frames = []
        border_errors = 0
        gutter_errors = 0

        for gr in range(rows):
            oy = gr * stride_y
            for gc in range(cols):
                ox = gc * stride_x
                for dx in range(frame_w + 2):
                    if canvas[oy][ox + dx] != 1:
                        border_errors += 1
                    if canvas[oy + frame_h + 1][ox + dx] != 1:
                        border_errors += 1
                for dy in range(frame_h + 2):
                    if canvas[oy + dy][ox] != 1:
                        border_errors += 1
                    if canvas[oy + dy][ox + frame_w + 1] != 1:
                        border_errors += 1

                if gc < cols - 1:
                    gx = ox + frame_w + 2
                    for dy in range(frame_h + 2):
                        if canvas[oy + dy][gx] != 0:
                            gutter_errors += 1
                if gr < rows - 1:
                    gy = oy + frame_h + 2
                    for dx in range(frame_w + 2):
                        if canvas[gy][ox + dx] != 0:
                            gutter_errors += 1

                inner = [canvas[oy + 1 + y][ox + 1:ox + 1 + frame_w] for y in range(frame_h)]
                layer_frames.append(inner)

        per_layer_results.append({
            'entry': entry,
            'frames': layer_frames,
            'polygons': poly_counts[key],
            'border_errors': border_errors,
            'gutter_errors': gutter_errors,
            'canvas': canvas,
        })

    frames_per_layer = cols * rows
    n_layers = len(per_layer_results)
    interleaved = []
    for pos in range(frames_per_layer):
        for li in range(n_layers):
            interleaved.append(per_layer_results[li]['frames'][pos])

    return interleaved, per_layer_results, user_per_dbu


def load_source_frames(bin_path, n_frames, frame_w, frame_h):
    with open(bin_path, 'rb') as f:
        raw = f.read()
    expected = n_frames * frame_w * frame_h
    if len(raw) != expected:
        raise ValueError(f'Expected {expected} bytes in {bin_path}, got {len(raw)}')
    frames = []
    pos = 0
    for _ in range(n_frames):
        grid = []
        for _ in range(frame_h):
            grid.append(list(raw[pos:pos + frame_w]))
            pos += frame_w
        frames.append(grid)
    return frames


def write_png_rgb(path, width, height, rgb_rows):
    def png_chunk(chunk_type, payload):
        crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
        return struct.pack('>I', len(payload)) + chunk_type + payload + struct.pack('>I', crc)

    raw = bytearray()
    for row in rgb_rows:
        raw.append(0)
        raw.extend(row)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    data = (
        b'\x89PNG\r\n\x1a\n'
        + png_chunk(b'IHDR', ihdr)
        + png_chunk(b'IDAT', idat)
        + png_chunk(b'IEND', b'')
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def write_tile_png(path, meta, per_layer_results, px_per_um=4.0):
    die_w_um, die_h_um = TILE_SIZES_UM.get(meta.get('tile', '1x1'), (346.64, 160.72))
    img_w = int(round(die_w_um * px_per_um))
    img_h = int(round(die_h_um * px_per_um))

    bg = (18, 22, 30)
    rows_rgb = [bytearray(bg * img_w) for _ in range(img_h)]

    def fill_um_rect(x0, y0, x1, y1, col):
        ix0 = max(0, int(round(x0 * px_per_um)))
        ix1 = min(img_w, int(round(x1 * px_per_um)))
        iy0 = max(0, img_h - int(round(y1 * px_per_um)))
        iy1 = min(img_h, img_h - int(round(y0 * px_per_um)))
        r, g, b = col
        for y in range(iy0, iy1):
            row = rows_rgb[y]
            for x in range(ix0, ix1):
                p = x * 3
                row[p] = r
                row[p + 1] = g
                row[p + 2] = b

    # Core area tint
    fill_um_rect(3.36, 3.92, die_w_um - 3.36, die_h_um - 3.92, (26, 31, 42))

    # Show logic bay hint when soft obstructions are configured
    if meta.get('pl_soft_obstructions'):
        fill_um_rect(224.0, 3.92, die_w_um - 3.36, die_h_um - 3.92, (36, 46, 38))

    # Vertical Metal4 PDN stripe pairs on left and right margins
    for sx in (3.56, 6.86, 335.56, 338.86):
        fill_um_rect(sx, 3.62, sx + 1.60, die_h_um - 3.62, (140, 62, 62))

    # Top IO pin band
    fill_um_rect(12.0, die_h_um - 1.5, die_w_um - 12.0, die_h_um, (85, 110, 145))

    ox_um = meta['origin_nm'][0] / 1000.0
    oy_um = meta['origin_nm'][1] / 1000.0
    pitch_um = meta['pitch_nm'] / 1000.0
    grid_w = meta['grid_w_px']
    grid_h = meta['grid_h_px']

    # Paint Metal3 first (cyan/blue), then Metal4 on top (bright gold), blend overlap
    m3_canvas = None
    m4_canvas = None
    for res in per_layer_results:
        lname = res['entry'].get('layer_name', '')
        if lname == 'Metal3':
            m3_canvas = res['canvas']
        elif lname == 'Metal4':
            m4_canvas = res['canvas']

    for gy in range(grid_h):
        y1_um = oy_um + (grid_h - gy) * pitch_um
        y0_um = y1_um - pitch_um
        iy0 = max(0, img_h - int(round(y1_um * px_per_um)))
        iy1 = min(img_h, img_h - int(round(y0_um * px_per_um)))
        if iy1 <= iy0:
            iy1 = min(img_h, iy0 + 1)
        m3_row = m3_canvas[gy] if m3_canvas is not None else None
        m4_row = m4_canvas[gy] if m4_canvas is not None else None
        for gx in range(grid_w):
            v3 = m3_row[gx] if m3_row is not None else 0
            v4 = m4_row[gx] if m4_row is not None else 0
            if not v3 and not v4:
                continue
            if v4 and v3:
                col = (240, 214, 120)
            elif v4:
                col = (242, 198, 72)
            else:
                col = (74, 178, 232)
            x0_um = ox_um + gx * pitch_um
            x1_um = x0_um + pitch_um
            ix0 = max(0, int(round(x0_um * px_per_um)))
            ix1 = min(img_w, int(round(x1_um * px_per_um)))
            if ix1 <= ix0:
                ix1 = min(img_w, ix0 + 1)
            r, g, b = col
            for y in range(iy0, iy1):
                row = rows_rgb[y]
                for x in range(ix0, ix1):
                    p = x * 3
                    row[p] = r
                    row[p + 1] = g
                    row[p + 2] = b

    # Die outline border
    for x in range(img_w):
        for y in (0, img_h - 1):
            p = x * 3
            rows_rgb[y][p:p + 3] = bytes((180, 190, 205))
    for y in range(img_h):
        for x in (0, img_w - 1):
            p = x * 3
            rows_rgb[y][p:p + 3] = bytes((180, 190, 205))

    write_png_rgb(path, img_w, img_h, rows_rgb)


def write_contact_sheet(path, frames, frame_w, frame_h, max_frames=48, sheet_cols=8, scale=4):
    count = min(len(frames), max_frames)
    sheet_rows = (count + sheet_cols - 1) // sheet_cols
    pad = 4
    border = 1
    cell_w = frame_w * scale + 2 * border
    cell_h = frame_h * scale + 2 * border
    img_w = pad + sheet_cols * (cell_w + pad)
    img_h = pad + sheet_rows * (cell_h + pad)

    bg = (40, 44, 52)
    border_col = (120, 130, 145)
    rows_rgb = [bytearray(bg * img_w) for _ in range(img_h)]

    for idx in range(count):
        sr = idx // sheet_cols
        sc = idx % sheet_cols
        ox = pad + sc * (cell_w + pad)
        oy = pad + sr * (cell_h + pad)
        for y in range(oy, oy + cell_h):
            row = rows_rgb[y]
            for x in range(ox, ox + cell_w):
                if y == oy or y == oy + cell_h - 1 or x == ox or x == ox + cell_w - 1:
                    p = x * 3
                    row[p] = border_col[0]
                    row[p + 1] = border_col[1]
                    row[p + 2] = border_col[2]

        frame = frames[idx]
        for fy in range(frame_h):
            frow = frame[fy]
            for sy in range(scale):
                row = rows_rgb[oy + border + fy * scale + sy]
                for fx in range(frame_w):
                    val = 0 if frow[fx] == 1 else 255
                    base_x = ox + border + fx * scale
                    for sx in range(scale):
                        p = (base_x + sx) * 3
                        row[p] = val
                        row[p + 1] = val
                        row[p + 2] = val

    write_png_rgb(path, img_w, img_h, rows_rgb)


def write_gif_ffmpeg(path, frames, frame_w, frame_h, fps=10, scale=6):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    raw = bytearray()
    for frame in frames:
        for row in frame:
            for px in row:
                raw.append(0 if px == 1 else 255)

    out_w = frame_w * scale
    out_h = frame_h * scale
    vf = (
        f'scale={out_w}:{out_h}:flags=neighbor,'
        'split[s0][s1];'
        '[s0]palettegen=max_colors=4:stats_mode=single[p];'
        '[s1][p]paletteuse=dither=none'
    )
    cmd = [
        'ffmpeg',
        '-y',
        '-v', 'error',
        '-f', 'rawvideo',
        '-pix_fmt', 'gray',
        '-s', f'{frame_w}x{frame_h}',
        '-r', str(fps),
        '-i', '-',
        '-vf', vf,
        '-loop', '0',
        path,
    ]
    subprocess.run(cmd, input=bytes(raw), check=True)


def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description='Verify GDS art round-trip and export tile PNG, contact sheet, and GIF')
    parser.add_argument('--gds', default=os.path.join(repo_root, 'macros', 'badapple_art.gds'))
    parser.add_argument('--meta', default=None)
    parser.add_argument('--source-bin', default=None)
    parser.add_argument('--tile-png', default=None)
    parser.add_argument('--contact-sheet', default=None)
    parser.add_argument('--per-layer-sheets', action='store_true')
    parser.add_argument('--gif', default=None)
    parser.add_argument('--fps', type=int, default=10)
    args = parser.parse_args()

    stem = os.path.splitext(os.path.abspath(args.gds))[0]
    base = os.path.basename(stem)
    suffix = base[len('badapple_art'):] if base.startswith('badapple_art') else '_' + base
    out_dir = os.path.join(repo_root, 'tools', 'out')
    args.meta = args.meta or stem + '.json'
    args.source_bin = args.source_bin or os.path.join(out_dir, f'source_frames{suffix}.bin')
    args.tile_png = args.tile_png or os.path.join(out_dir, f'tile{suffix}.png')
    args.contact_sheet = args.contact_sheet or os.path.join(out_dir, f'contact_sheet{suffix}.png')
    args.gif = args.gif or os.path.join(out_dir, f'badapple_from_gds{suffix}.gif')

    for p in (args.tile_png, args.contact_sheet, args.gif):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)

    with open(args.meta, 'r') as f:
        meta = json.load(f)

    gds_frames, per_layer_results, user_per_dbu = rebuild_frames_from_gds(args.gds, meta)
    compare = os.path.exists(args.source_bin)
    if compare:
        src_frames = load_source_frames(args.source_bin, meta['n_frames'], meta['frame_w'], meta['frame_h'])
        if len(gds_frames) != len(src_frames):
            raise RuntimeError(f'Frame count mismatch: gds={len(gds_frames)} src={len(src_frames)}')
    else:
        src_frames = gds_frames
        print(f'No source frames at {args.source_bin}: render only (run tools/gen_art.py to compare)')

    n_layers = len(per_layer_results)
    mismatches = 0
    total_pixels = meta['n_frames'] * meta['frame_w'] * meta['frame_h']
    for idx in range(meta['n_frames']):
        gf = gds_frames[idx]
        sf = src_frames[idx]
        for y in range(meta['frame_h']):
            gr = gf[y]
            sr = sf[y]
            for x in range(meta['frame_w']):
                if gr[x] != sr[x]:
                    mismatches += 1

    write_tile_png(args.tile_png, meta, per_layer_results)
    write_contact_sheet(args.contact_sheet, gds_frames, meta['frame_w'], meta['frame_h'])
    gif_scale = 8 if meta['frame_w'] <= 32 else (6 if meta['frame_w'] <= 48 else 4)
    write_gif_ffmpeg(args.gif, gds_frames, meta['frame_w'], meta['frame_h'], fps=args.fps, scale=gif_scale)

    written_paths = [args.tile_png, args.contact_sheet, args.gif]
    if args.per_layer_sheets or n_layers > 1:
        sheet_dir = os.path.dirname(os.path.abspath(args.contact_sheet))
        for res in per_layer_results:
            tag = layer_sheet_tag(res['entry'])
            layer_sheet_path = os.path.join(sheet_dir, f'contact_sheet{suffix}_{tag}.png')
            write_contact_sheet(layer_sheet_path, res['frames'], meta['frame_w'], meta['frame_h'], max_frames=48)
            written_paths.append(layer_sheet_path)

    total_polys = sum(r['polygons'] for r in per_layer_results)
    total_border_err = sum(r['border_errors'] for r in per_layer_results)
    total_gutter_err = sum(r['gutter_errors'] for r in per_layer_results)

    for res in per_layer_results:
        entry = res['entry']
        lname = entry.get('layer_name', 'Layer')
        gl = entry['layer']
        gd = entry['datatype']
        print(
            f'LAYER {lname}({gl}/{gd}): frames={len(res["frames"])} polygons={res["polygons"]} '
            f'border_errors={res["border_errors"]} gutter_errors={res["gutter_errors"]}'
        )

    print(
        ('ROUNDTRIP' if compare else 'RENDER') + f': layers={n_layers} frames={len(gds_frames)} pixels={total_pixels} '
        f'polygons={total_polys} mismatches={mismatches} '
        f'border_errors={total_border_err} gutter_errors={total_gutter_err} '
        f'dbu_um={user_per_dbu:.6f}'
    )
    print('Wrote ' + ', '.join(written_paths))

    if mismatches != 0 or total_border_err != 0 or total_gutter_err != 0:
        sys.exit(1)


if __name__ == '__main__':
    main()
