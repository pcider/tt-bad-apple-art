#!/usr/bin/env python3
# Converts raw 640x480 monochrome frames from tb_video.v into PNGs using only
# Python stdlib (zlib + struct) and compares them pixel-exact against the
# reference renderer in tools/gen_video_rom.py (checkerboard interlace: the
# picture at half-frame h merges half-frames h and h - 1, then Scale2x).
# test/out/manifest.txt gives each frame's song ticks since reset or wrap and
# the half-frame index the RTL held; both are checked against the reference.

import json
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom


def png_chunk(tag, data):
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)


def write_gray_png(path, width, height, rows):
    sig = b'\x89PNG\r\n\x1a\n'
    ihdr = struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0)
    raw = bytearray()
    for row in rows:
        raw.append(0)
        raw.extend(row)
    idat = zlib.compress(bytes(raw), level=6)
    png = sig + png_chunk(b'IHDR', ihdr) + png_chunk(b'IDAT', idat) + png_chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(png)


def main():
    params_path = os.path.join(ROOT, 'tools', 'video_params.json')
    with open(params_path, 'r') as f:
        params = json.load(f)

    with open(os.path.join(ROOT, 'test', 'out', 'manifest.txt')) as f:
        cases = [ln.split() for ln in f if ln.strip()]

    total_mismatches = 0
    total_pixels = 0
    index_errors = 0
    nonblank = 0

    for name, rel_ticks, rtl_h in cases:
        rel_ticks = int(rel_ticks)
        rtl_h = int(rtl_h)
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        png_path = os.path.join(ROOT, 'test', 'out', name + '.png')
        with open(raw_path, 'rb') as f:
            sim_bytes = f.read()
        if len(sim_bytes) != 640 * 480:
            raise ValueError('unexpected raw size for %s: %d' % (name, len(sim_bytes)))

        sim_rows = [sim_bytes[y * 640:(y + 1) * 640] for y in range(480)]
        write_gray_png(png_path, 640, 480, sim_rows)

        h = gen_video_rom.checker_index_for_tick(params, rel_ticks)
        if h != rtl_h:
            index_errors += 1
        ref_rows = gen_video_rom.render_vga_frame_from_params(params, h)

        mismatches = 0
        for y in range(480):
            sr = sim_rows[y]
            rr = ref_rows[y]
            if sr != rr:
                for x in range(640):
                    if sr[x] != rr[x]:
                        mismatches += 1
        if any(b for b in sim_bytes):
            nonblank += 1
        total_mismatches += mismatches
        total_pixels += 640 * 480
        print('FRAME %-22s ticks=%7d half-frame ref=%3d rtl=%3d mismatches=%d' % (
            name, rel_ticks, h, rtl_h, mismatches
        ))

    print('VIDEO_COMPARE: frames=%d (%d not all black) pixels=%d total_mismatches=%d index_errors=%d' % (
        len(cases), nonblank, total_pixels, total_mismatches, index_errors
    ))
    if total_mismatches != 0 or index_errors != 0 or not cases:
        print('VIDEO_COMPARE: FAIL')
        return 1
    print('VIDEO_COMPARE: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
