#!/usr/bin/env python3
# Independent DRC checker for the Bad Apple!! art GDS layer.
# Checks manufacturing grid (5 nm), min width, min spacing (including wide-metal spacing
# and Euclidean diagonal spacing), corner-only contacts, min area, and max unslotted width.

import argparse
import bisect
import collections
import math
import os
import struct
import sys

# Default gf180mcuD Metal3/Metal4 rules from wafer-space/gf180mcu:
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/metal3.drc
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/metal4.drc
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/mslot.drc
#   gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/geom.drc
LAYER_RULES = {
    (42, 0): {
        'name': 'Metal3',
        'grid_nm': 5,
        'min_width_nm': 280,
        'min_space_nm': 280,
        'wide_thresh_nm': 10000,
        'wide_space_nm': 300,
        'min_area_nm2': 144400,
        'max_unslotted_nm': 30000,
    },
    (46, 0): {
        'name': 'Metal4',
        'grid_nm': 5,
        'min_width_nm': 280,
        'min_space_nm': 280,
        'wide_thresh_nm': 10000,
        'wide_space_nm': 300,
        'min_area_nm2': 144400,
        'max_unslotted_nm': 30000,
    },
    (81, 0): {
        'name': 'Metal5 (11K MetalTop)',
        'grid_nm': 5,
        'min_width_nm': 440,
        'min_space_nm': 460,
        'wide_thresh_nm': 10000,
        'wide_space_nm': 600,
        'min_area_nm2': 562500,
        'max_unslotted_nm': 30000,
    },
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
        rec_len, rec_type, _ = struct.unpack_from('>HBB', data, pos)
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

    return units, cells


def parse_layer_arg(spec):
    spec = spec.strip()
    if spec == 'Metal3':
        return (42, 0)
    if spec == 'Metal4':
        return (46, 0)
    if spec == 'Metal5':
        return (81, 0)
    parts = spec.split('/')
    if len(parts) == 2:
        return (int(parts[0]), int(parts[1]))
    raise ValueError(f'Unsupported layer spec: {spec}')


def parse_layers_arg(spec):
    if spec.strip().lower() == 'auto':
        return None
    parts = [p.strip() for p in spec.split(',') if p.strip()]
    if not parts:
        raise ValueError(f'No layers specified: {spec}')
    layers = []
    seen = set()
    for p in parts:
        lay = parse_layer_arg(p)
        if lay not in seen:
            seen.add(lay)
            layers.append(lay)
    return layers


def discover_art_layers(cells, cell_name):
    if cell_name not in cells:
        raise ValueError(f'Cell {cell_name} not found')
    layers = []
    seen = set()
    for lay, dt, _ in cells[cell_name]:
        key = (lay, dt)
        if key != (0, 0) and key not in seen:
            seen.add(key)
            layers.append(key)
    if not layers:
        raise ValueError(f'No non-PR art layers found in cell {cell_name}')
    return layers


def check_drc_on_cells(units, cells, cell_name, art_layer, rules):
    dbu_nm = int(round(units[1] * 1e9))
    if cell_name not in cells:
        raise ValueError(f'Cell {cell_name} not found')

    grid_nm = rules['grid_nm']
    min_w = rules['min_width_nm']
    min_s = rules['min_space_nm']
    wide_thresh = rules['wide_thresh_nm']
    wide_s = rules['wide_space_nm']
    min_area = rules['min_area_nm2']
    max_unslotted = rules['max_unslotted_nm']

    offgrid_violations = 0
    non_ortho_violations = 0
    out_of_bounds_violations = 0
    pr_rect = None
    rects = []

    for lay, dt, pts in cells[cell_name]:
        if (lay, dt) not in ((0, 0), art_layer):
            continue
        if len(pts) < 4 or pts[0] != pts[-1]:
            non_ortho_violations += 1
            continue
        pts_nm = [(x * dbu_nm, y * dbu_nm) for x, y in pts]
        for x, y in pts_nm:
            if x % grid_nm != 0 or y % grid_nm != 0:
                offgrid_violations += 1

        # Verify orthogonal edges
        is_rect = len(pts_nm) == 5
        for k in range(len(pts_nm) - 1):
            x0, y0 = pts_nm[k]
            x1, y1 = pts_nm[k + 1]
            if x0 != x1 and y0 != y1:
                non_ortho_violations += 1
                is_rect = False

        if not is_rect:
            non_ortho_violations += 1
            continue

        xs_p = [p[0] for p in pts_nm[:-1]]
        ys_p = [p[1] for p in pts_nm[:-1]]
        rx0, rx1 = min(xs_p), max(xs_p)
        ry0, ry1 = min(ys_p), max(ys_p)
        if rx1 <= rx0 or ry1 <= ry0:
            non_ortho_violations += 1
            continue

        if (lay, dt) == (0, 0):
            pr_rect = (rx0, ry0, rx1, ry1)
        elif (lay, dt) == art_layer:
            rects.append((rx0, ry0, rx1, ry1))

    if pr_rect is not None:
        px0, py0, px1, py1 = pr_rect
        for rx0, ry0, rx1, ry1 in rects:
            if rx0 < px0 or ry0 < py0 or rx1 > px1 or ry1 > py1:
                out_of_bounds_violations += 1

    if not rects:
        raise ValueError(f'No polygons found on art layer {art_layer}')

    # Exact rectilinear coordinate compression for Boolean union of all art rectangles.
    xs = sorted({x for r in rects for x in (r[0], r[2])})
    ys = sorted({y for r in rects for y in (r[1], r[3])})
    nx = len(xs) - 1
    ny = len(ys) - 1
    x_idx = {x: i for i, x in enumerate(xs)}
    y_idx = {y: j for j, y in enumerate(ys)}

    occ = [bytearray(nx) for _ in range(ny)]
    for rx0, ry0, rx1, ry1 in rects:
        ix0 = x_idx[rx0]
        ix1 = x_idx[rx1]
        iy0 = y_idx[ry0]
        iy1 = y_idx[ry1]
        for j in range(iy0, iy1):
            row = occ[j]
            for i in range(ix0, ix1):
                row[i] = 1

    # 1. Corner-only (diagonal) contacts at every interior vertex
    corner_violations = 0
    for j in range(ny - 1):
        r0 = occ[j]
        r1 = occ[j + 1]
        for i in range(nx - 1):
            a = r0[i]
            b = r0[i + 1]
            c = r1[i]
            d = r1[i + 1]
            if (a == 1 and d == 1 and b == 0 and c == 0) or (b == 1 and c == 1 and a == 0 and d == 0):
                corner_violations += 1

    # 2. Minimum width & orthogonal minimum spacing (horizontal and vertical scans)
    width_violations = 0
    space_violations = 0
    wide_space_violations = 0

    for j in range(ny):
        row = occ[j]
        i = 0
        while i < nx:
            val = row[i]
            start = i
            while i < nx and row[i] == val:
                i += 1
            span_nm = xs[i] - xs[start]
            if val == 1:
                if span_nm < min_w:
                    width_violations += 1
            else:
                if start > 0 and i < nx:
                    if span_nm < min_s:
                        space_violations += 1
                    elif span_nm < wide_s:
                        wide_space_violations += 1

    for i in range(nx):
        j = 0
        while j < ny:
            val = occ[j][i]
            start = j
            while j < ny and occ[j][i] == val:
                j += 1
            span_nm = ys[j] - ys[start]
            if val == 1:
                if span_nm < min_w:
                    width_violations += 1
            else:
                if start > 0 and j < ny:
                    if span_nm < min_s:
                        space_violations += 1
                    elif span_nm < wide_s:
                        wide_space_violations += 1

    # 3. Euclidean spacing between nearby non-touching metal boundary cells
    # Check any pair of metal cells within wide_s in both X and Y that do not share an edge/corner.
    euclid_space_violations = 0
    search_r = max(min_s, wide_s)
    boundary_cells = []
    for j in range(ny):
        row = occ[j]
        for i in range(nx):
            if row[i] == 1:
                if (i == 0 or i == nx - 1 or j == 0 or j == ny - 1 or
                        row[i - 1] == 0 or row[i + 1] == 0 or
                        occ[j - 1][i] == 0 or occ[j + 1][i] == 0):
                    boundary_cells.append((i, j))

    for i, j in boundary_cells:
        cx0, cx1 = xs[i], xs[i + 1]
        cy0, cy1 = ys[j], ys[j + 1]
        ni0 = max(0, bisect.bisect_left(xs, cx0 - search_r) - 1)
        ni1 = min(nx, bisect.bisect_right(xs, cx1 + search_r))
        nj0 = max(0, bisect.bisect_left(ys, cy0 - search_r) - 1)
        nj1 = min(ny, bisect.bisect_right(ys, cy1 + search_r))
        for jj in range(nj0, nj1):
            r_jj = occ[jj]
            oy0, oy1 = ys[jj], ys[jj + 1]
            dy_gap = max(0, oy0 - cy1, cy0 - oy1)
            for ii in range(ni0, ni1):
                if r_jj[ii] != 1:
                    continue
                if abs(ii - i) <= 1 and abs(jj - j) <= 1:
                    continue
                ox0, ox1 = xs[ii], xs[ii + 1]
                dx_gap = max(0, ox0 - cx1, cx0 - ox1)
                if dx_gap == 0 and dy_gap == 0:
                    continue
                dist = math.hypot(dx_gap, dy_gap)
                if dist < min_s:
                    euclid_space_violations += 1
                elif dist < wide_s:
                    wide_space_violations += 1

    # 4. Connected components: min area (M4.3) and max unslotted width (MSLOT.1)
    min_area_violations = 0
    slot_violations = 0
    visited = [bytearray(nx) for _ in range(ny)]
    comp_count = 0

    for j0 in range(ny):
        for i0 in range(nx):
            if occ[j0][i0] != 1 or visited[j0][i0]:
                continue
            comp_count += 1
            q = collections.deque([(i0, j0)])
            visited[j0][i0] = 1
            area_nm2 = 0
            min_x = xs[i0]
            max_x = xs[i0 + 1]
            min_y = ys[j0]
            max_y = ys[j0 + 1]
            while q:
                ci, cj = q.popleft()
                area_nm2 += (xs[ci + 1] - xs[ci]) * (ys[cj + 1] - ys[cj])
                if xs[ci] < min_x:
                    min_x = xs[ci]
                if xs[ci + 1] > max_x:
                    max_x = xs[ci + 1]
                if ys[cj] < min_y:
                    min_y = ys[cj]
                if ys[cj + 1] > max_y:
                    max_y = ys[cj + 1]
                if ci > 0 and occ[cj][ci - 1] == 1 and not visited[cj][ci - 1]:
                    visited[cj][ci - 1] = 1
                    q.append((ci - 1, cj))
                if ci + 1 < nx and occ[cj][ci + 1] == 1 and not visited[cj][ci + 1]:
                    visited[cj][ci + 1] = 1
                    q.append((ci + 1, cj))
                if cj > 0 and occ[cj - 1][ci] == 1 and not visited[cj - 1][ci]:
                    visited[cj - 1][ci] = 1
                    q.append((ci, cj - 1))
                if cj + 1 < ny and occ[cj + 1][ci] == 1 and not visited[cj + 1][ci]:
                    visited[cj + 1][ci] = 1
                    q.append((ci, cj + 1))

            if area_nm2 < min_area:
                min_area_violations += 1
            if (max_x - min_x) > max_unslotted and (max_y - min_y) > max_unslotted:
                slot_violations += 1

    # Note: wide_space_violations above conservatively checks wide_s against ALL metal,
    # which is strictly stronger than checking only > wide_thresh x wide_thresh regions.
    results = {
        'polygons': len(rects),
        'components': comp_count,
        'grid_cells': nx * ny,
        'offgrid': offgrid_violations,
        'non_ortho': non_ortho_violations,
        'out_of_bounds': out_of_bounds_violations,
        'min_width': width_violations,
        'min_space': space_violations + euclid_space_violations,
        'wide_space': wide_space_violations,
        'corner_contacts': corner_violations,
        'min_area': min_area_violations,
        'max_unslotted_width': slot_violations,
        'wide_thresh_nm': wide_thresh,
    }
    total = (
        results['offgrid']
        + results['non_ortho']
        + results['out_of_bounds']
        + results['min_width']
        + results['min_space']
        + results['wide_space']
        + results['corner_contacts']
        + results['min_area']
        + results['max_unslotted_width']
    )
    results['total_violations'] = total
    return results


def check_drc(gds_path, cell_name, art_layer, rules):
    units, cells = read_gds(gds_path)
    return check_drc_on_cells(units, cells, cell_name, art_layer, rules)


def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description='DRC checker for Bad Apple!! art GDS layers')
    parser.add_argument('--gds', default=os.path.join(repo_root, 'macros', 'badapple_art.gds'))
    parser.add_argument('--cell', default='badapple_art')
    parser.add_argument('--layers', default='auto', help='Comma-separated art layers (e.g. 46/0,42/0) or auto')
    parser.add_argument('--layer', default=None, help='Deprecated alias for --layers')
    args = parser.parse_args()

    units, cells = read_gds(args.gds)
    layers_spec = args.layer if args.layer is not None else args.layers
    art_layers = parse_layers_arg(layers_spec)
    if art_layers is None:
        art_layers = discover_art_layers(cells, args.cell)

    grand_total = 0
    for art_layer in art_layers:
        rules = LAYER_RULES.get(art_layer, LAYER_RULES[(46, 0)])
        res = check_drc_on_cells(units, cells, args.cell, art_layer, rules)
        grand_total += res['total_violations']

        lay_name = rules['name']
        poly_n = res['polygons']
        comp_n = res['components']
        print(f'DRC ({lay_name} {art_layer[0]}/{art_layer[1]}): polygons={poly_n} components={comp_n}')
        print(
            '  offgrid={offgrid} non_ortho={non_ortho} out_of_bounds={out_of_bounds} '
            'min_width={min_width} min_space={min_space} wide_space={wide_space} '
            'corner_contacts={corner_contacts} min_area={min_area} '
            'max_unslotted_width={max_unslotted_width}'.format(**res)
        )
        print('  TOTAL_VIOLATIONS={total_violations}'.format(**res))

    if len(art_layers) > 1:
        print(f'ALL_LAYERS_TOTAL_VIOLATIONS={grand_total}')

    if grand_total != 0:
        sys.exit(1)


if __name__ == '__main__':
    main()
