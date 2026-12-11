#!/usr/bin/env python3
# Usage: python3 tools/art_viewer.py [--gds gds/tt_um_pcider_bad_apple_vga.gds] [--out docs/]
#        [--meta docs/art_frames.json] [--scale 6] [--sub 4] [--fps 12.5] [--wires] [--sheet]
#
# Reads the Bad Apple!! Metal4 art back out of the submitted GDS and writes
#   art_tile.png      the whole tile's Metal4: the chip's own wires grey, the art gold
#   art_flipbook.gif  the 575 film frames in film order, exactly as drawn (wire cuts included;
#                     --wires also paints the chip's wires grey, about 3x the file size)
#   art_sheet.png     with --sheet: every frame on one contact sheet
# Python 3 standard library only. Art is told apart from wiring by connectivity: Metal4 that
# touches no Via3 and no pin or power stripe (46/10) is floating art. Frame boxes come from
# docs/art_frames.json; the Bad Apple video is not needed.

import argparse
import json
import math
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GDS = os.path.join('gds', 'tt_um_pcider_bad_apple_vga.gds')
META = os.path.join('docs', 'art_frames.json')

BG, WIRE, ART, CLEAR = 0, 1, 2, 3
PALETTE = [(14, 17, 24), (104, 108, 120), (242, 192, 64), (0, 0, 0)]


def real8(raw):
    if raw == bytes(8):
        return 0.0
    sign = -1.0 if raw[0] & 0x80 else 1.0
    return sign * int.from_bytes(raw[1:8], 'big') / float(1 << 56) * 16.0 ** ((raw[0] & 0x7f) - 64)


def read_gds(path, top, layers):
    data = open(path, 'rb').read()
    shapes = {k: [] for k in layers}
    other = 0
    nm = 1.0
    pos = 0
    cell = kind = lay = dt = xy = None
    while pos + 4 <= len(data):
        size, rtype = struct.unpack_from('>HB', data, pos)
        if size < 4:
            break
        body = data[pos + 4:pos + size]
        pos += size
        if rtype == 0x03:
            nm = real8(body[8:16]) * 1e9
        elif rtype == 0x06:
            cell = body.rstrip(b'\0').decode('ascii')
        elif rtype in (0x08, 0x09, 0x2d):
            kind, lay, dt, xy = rtype, None, 0, None
        elif kind and rtype == 0x0d:
            lay = struct.unpack('>h', body)[0]
        elif kind and rtype in (0x0e, 0x2e):
            dt = struct.unpack('>h', body)[0]
        elif kind and rtype == 0x10:
            v = struct.unpack('>%di' % (len(body) // 4), body)
            xy = [(int(round(v[i] * nm)), int(round(v[i + 1] * nm))) for i in range(0, len(v), 2)]
        elif rtype == 0x11:
            if kind and (lay, dt) in shapes:
                if cell == top and kind != 0x09:
                    shapes[(lay, dt)].extend(poly_rects(xy))
                else:
                    other += 1
            kind = None
    if other:
        print('warning: %d Metal4/Via3 shapes outside %s or as paths were skipped' % (other, top))
    return shapes


def poly_rects(pts):
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    xs = sorted({p[0] for p in pts})
    ys = sorted({p[1] for p in pts})
    if len(pts) == 4 and len(xs) == 2 and len(ys) == 2:
        return [(xs[0], ys[0], xs[1], ys[1])]
    vert = []
    for i, (xa, ya) in enumerate(pts):
        xb, yb = pts[(i + 1) % len(pts)]
        if xa == xb:
            vert.append((xa, min(ya, yb), max(ya, yb)))
        elif ya != yb:
            raise ValueError('non-rectilinear polygon at (%d, %d)' % (xa, ya))
    rects = []
    for ya, yb in zip(ys, ys[1:]):
        mid = (ya + yb) / 2.0
        cut = sorted(x for x, lo, hi in vert if lo < mid < hi)
        rects.extend((cut[i], ya, cut[i + 1], yb) for i in range(0, len(cut) - 1, 2))
    return rects


def split_art(m4, anchors, bin_nm=2000):
    rects = m4 + anchors
    parent = list(range(len(rects)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    bins = {}
    for i, (x0, y0, x1, y1) in enumerate(rects):
        for bx in range(x0 // bin_nm, x1 // bin_nm + 1):
            for by in range(y0 // bin_nm, y1 // bin_nm + 1):
                cell = bins.setdefault((bx, by), [])
                for j in cell:
                    a = rects[j]
                    if a[0] <= x1 and x0 <= a[2] and a[1] <= y1 and y0 <= a[3]:
                        ri, rj = find(i), find(j)
                        if ri != rj:
                            parent[ri] = rj
                cell.append(i)
    wired = {find(i) for i in range(len(m4), len(rects))}
    art, wire = [], []
    for i, r in enumerate(m4):
        (wire if find(i) in wired else art).append(r)
    return art, wire


class Canvas:
    def __init__(self, x0, y1, w, h, px_per_nm):
        self.x0, self.y1, self.w, self.h, self.s = x0, y1, w, h, px_per_nm
        self.px = bytearray(w * h)

    def fill(self, rects, colour):
        w, h, s = self.w, self.h, self.s
        for x0, y0, x1, y1 in rects:
            a, b = math.floor((x0 - self.x0) * s + 0.5), math.floor((x1 - self.x0) * s + 0.5)
            if b <= a:
                a = math.floor(((x0 + x1) / 2.0 - self.x0) * s)
                b = a + 1
            t, u = math.floor((self.y1 - y1) * s + 0.5), math.floor((self.y1 - y0) * s + 0.5)
            if u <= t:
                t = math.floor((self.y1 - (y0 + y1) / 2.0) * s)
                u = t + 1
            a, b, t, u = max(a, 0), min(b, w), max(t, 0), min(u, h)
            if a >= b or t >= u:
                continue
            run = bytes([colour]) * (b - a)
            for y in range(t, u):
                self.px[y * w + a:y * w + b] = run

    def crop(self, x, y, w, h):
        return bytearray().join(self.px[(y + r) * self.w + x:(y + r) * self.w + x + w] for r in range(h))


def write_png(path, w, h, px, palette):
    bits = 1 if len(palette) <= 2 else 2 if len(palette) <= 4 else 4 if len(palette) <= 16 else 8
    per = 8 // bits
    raw = bytearray()
    for y in range(h):
        row = px[y * w:(y + 1) * w] + bytes(-w % per)
        raw.append(0)
        for i in range(0, len(row), per):
            v = 0
            for p in row[i:i + per]:
                v = (v << bits) | p
            raw.append(v)

    def chunk(tag, body):
        return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body) & 0xffffffff)

    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n'
                + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, bits, 3, 0, 0, 0))
                + chunk(b'PLTE', b''.join(bytes(c) for c in palette))
                + chunk(b'IDAT', zlib.compress(bytes(raw), 9))
                + chunk(b'IEND', b''))


def lzw(px, min_bits):
    clear = 1 << min_bits
    nxt, size = clear + 2, min_bits + 1
    out = bytearray()
    acc = nacc = 0
    table = {}

    def emit(code):
        nonlocal acc, nacc
        acc |= code << nacc
        nacc += size
        while nacc >= 8:
            out.append(acc & 0xff)
            acc >>= 8
            nacc -= 8

    emit(clear)
    cur = px[0]
    for k in px[1:]:
        key = (cur << 8) | k
        code = table.get(key)
        if code is not None:
            cur = code
            continue
        emit(cur)
        if nxt < 4096:
            table[key] = nxt
            if nxt == 1 << size:
                size += 1
            nxt += 1
        else:
            emit(clear)
            table.clear()
            nxt, size = clear + 2, min_bits + 1
        cur = k
    emit(cur)
    if nxt == 1 << size and size < 12:
        size += 1
    emit(clear + 1)
    if nacc:
        out.append(acc & 0xff)
    return bytes(out)


def write_gif(path, w, h, frames, palette, delay_cs):
    out = bytearray(b'GIF89a' + struct.pack('<HHBBB', w, h, 0xf1, 0, 0))
    out += b''.join(bytes(c) for c in palette)
    out += b'\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00'
    prev = None
    for px in frames:
        if prev is None:
            box = (0, 0, w, h)
            sub = px
        else:
            rows = [y for y in range(h) if px[y * w:(y + 1) * w] != prev[y * w:(y + 1) * w]]
            if not rows:
                box, sub = (0, 0, 1, 1), bytes([CLEAR])
            else:
                cols = [x for x in range(w) if any(px[y * w + x] != prev[y * w + x] for y in rows)]
                x0, x1, y0, y1 = cols[0], cols[-1] + 1, rows[0], rows[-1] + 1
                box = (x0, y0, x1 - x0, y1 - y0)
                sub = bytearray()
                for y in range(y0, y1):
                    for x in range(x0, x1):
                        p = px[y * w + x]
                        sub.append(p if p != prev[y * w + x] else CLEAR)
        out += b'\x21\xf9\x04\x05' + struct.pack('<H', delay_cs) + bytes([CLEAR, 0])
        out += b'\x2c' + struct.pack('<HHHHB', box[0], box[1], box[2], box[3], 0)
        data = lzw(sub, 2)
        out.append(2)
        for i in range(0, len(data), 255):
            out.append(len(data[i:i + 255]))
            out += data[i:i + 255]
        out.append(0)
        prev = px
    out.append(0x3b)
    with open(path, 'wb') as f:
        f.write(out)


def main():
    ap = argparse.ArgumentParser(description='Read the Metal4 Bad Apple!! art back out of the GDS and render it')
    ap.add_argument('--gds', default=os.path.join(ROOT, GDS))
    ap.add_argument('--meta', default=os.path.join(ROOT, META))
    ap.add_argument('--out', default=os.path.join(ROOT, 'docs'))
    ap.add_argument('--scale', type=float, default=6.0, help='tile picture pixels per um')
    ap.add_argument('--sub', type=int, default=4, help='flipbook pixels per art pixel')
    ap.add_argument('--fps', type=float, default=12.5)
    ap.add_argument('--wires', action='store_true', help='show the chip wires in the flipbook too')
    ap.add_argument('--sheet', action='store_true', help='also write art_sheet.png')
    args = ap.parse_args()

    meta = json.load(open(args.meta))
    m4, pins, via3 = (tuple(meta[k]) for k in ('metal4', 'metal4_pins', 'via3'))
    shapes = read_gds(args.gds, meta['top_cell'], [m4, pins, via3])
    art, wire = split_art(shapes[m4], shapes[pins] + shapes[via3])
    wire += shapes[pins]
    area = lambda rs: sum((r[2] - r[0]) * (r[3] - r[1]) for r in rs) / 1e6
    print('Metal4: %d wire and pin rects, %d floating art rects (%.2f um2)' % (len(wire), len(art), area(art)))
    os.makedirs(args.out, exist_ok=True)

    dx0, dy0, dx1, dy1 = meta['die_nm']
    s = args.scale / 1000.0
    tile = Canvas(dx0, dy1, round((dx1 - dx0) * s), round((dy1 - dy0) * s), s)
    tile.fill(wire, WIRE)
    tile.fill(art, ART)
    tile_png = os.path.join(args.out, 'art_tile.png')
    write_png(tile_png, tile.w, tile.h, tile.px, PALETTE[:3])

    pitch, sub = meta['pitch_nm'], args.sub
    (ox, oy), (gw, gh), (fw, fh) = meta['origin_nm'], meta['grid_px'], meta['frame_px']
    film = Canvas(ox, oy + gh * pitch, gw * sub, gh * sub, sub / float(pitch))
    if args.wires:
        film.fill(wire, WIRE)
    film.fill(art, ART)
    frames = []
    outside = sum(1 for r in art if r[0] < ox or r[1] < oy or r[2] > ox + gw * pitch or r[3] > oy + gh * pitch)
    for f in meta['frames']:
        x0, y0, x1, y1 = f['box_nm']
        frames.append(film.crop((x0 - ox) // pitch * sub, (oy + gh * pitch - y1) // pitch * sub, fw * sub, fh * sub))
    kept = sum(px.count(ART) for px in frames) / float(len(frames) * fw * fh * sub * sub)
    gif = os.path.join(args.out, 'art_flipbook.gif')
    write_gif(gif, fw * sub, fh * sub, frames, PALETTE, max(2, round(100 / args.fps)))
    written = [tile_png, gif]

    if args.sheet:
        cols, gap = meta['cols'], sub
        rows = (len(frames) + cols - 1) // cols
        cw, ch = fw * sub + gap, fh * sub + gap
        sheet = Canvas(0, 0, cols * cw + gap, rows * ch + gap, 1)
        for i, px in enumerate(frames):
            r, c = divmod(i, cols)
            for y in range(fh * sub):
                o = (gap + r * ch + y) * sheet.w + gap + c * cw
                sheet.px[o:o + fw * sub] = px[y * fw * sub:(y + 1) * fw * sub]
        written.append(os.path.join(args.out, 'art_sheet.png'))
        write_png(written[-1], sheet.w, sheet.h, sheet.px, PALETTE[:3])

    print('%d frames of %dx%d px, %.1f%% of frame area is art metal, %d art rects outside the film grid'
          % (len(frames), fw, fh, kept * 100, outside))
    for p in written:
        print('wrote %s (%d bytes)' % (os.path.relpath(p), os.path.getsize(p)))
    if outside:
        sys.exit('art found outside the film grid: is %s right for this GDS?' % args.meta)


if __name__ == '__main__':
    main()
