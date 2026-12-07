#!/usr/bin/env python3
# Converts raw 640x480 frames from tb_video.v into PNGs using only Python stdlib
# (zlib + struct) and compares them pixel-exact against the transform-study
# reference renderer in tools/gen_transform.py. Also checks that the frame index
# the RTL latched (from the tb log) is the one the song time selects.

import os
import re
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_transform

BASE_CASES = [
    ('frame_014s', 168000),
    ('frame_029s', 348000),
    ('frame_056s', 672000),
    ('frame_060s', 720000),
    ('frame_065s', 780000),
    ('frame_121s', 1452000),
    ('frame_125s', 1505000),
]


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


def tb_frames(log_path):
    # CAPTURED test/out/<name>.raw at song_ticks=... (kf_song=K, rom_kf=R, ...)
    out = {}
    if not os.path.exists(log_path):
        return out
    with open(log_path) as f:
        for line in f:
            m = re.search(r'CAPTURED test/out/(\S+)\.raw .*kf_song=(\d+), rom_kf=(\d+)', line)
            if m:
                out[m.group(1)] = (int(m.group(2)), int(m.group(3)))
    return out


def main():
    cfg, q = gen_transform.load_variant()
    bs = gen_transform.Basis(cfg)
    latched = tb_frames(os.path.join(ROOT, 'test', 'out', 'tb_video.log'))

    cases = []
    for base, song_ticks in BASE_CASES:
        cases.append((base, song_ticks, False, 0))
        cases.append((base + '_odd', song_ticks, False, 1))
        cases.append((base + '_hard', song_ticks, True, 0))

    total_mismatches = 0
    total_pixels = 0
    index_errors = 0

    for name, song_ticks, hard_edges, frame_odd in cases:
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        png_path = os.path.join(ROOT, 'test', 'out', name + '.png')
        with open(raw_path, 'rb') as f:
            sim_bytes = f.read()
        if len(sim_bytes) != 640 * 480:
            raise ValueError('unexpected raw size for %s: %d' % (name, len(sim_bytes)))

        sim_rows = [sim_bytes[y * 640:(y + 1) * 640] for y in range(480)]
        write_gray_png(png_path, 640, 480, sim_rows)

        fr, ref_rows = gen_transform.render_vga_at_ticks(cfg, q, song_ticks, hard_edges, frame_odd, bs)
        if name in latched and latched[name] != (fr, fr):
            print('FRAME %s: RTL latched kf_song/rom_kf=%s, reference frame %d' % (name, latched[name], fr))
            index_errors += 1

        mismatches = 0
        for y in range(480):
            sr = sim_rows[y]
            rr = ref_rows[y]
            if sr != rr:
                for x in range(640):
                    if sr[x] != rr[x]:
                        mismatches += 1
        total_mismatches += mismatches
        total_pixels += 640 * 480
        print('FRAME %s (t=%.1fs, frame=%d, group=%d/%d, hard=%d, odd=%d): mismatches=%d -> %s' % (
            name, song_ticks / 12000.0, fr, fr // cfg['t_blk'], fr % cfg['t_blk'], int(hard_edges), frame_odd,
            mismatches, png_path
        ))

    if not latched:
        print('VIDEO_COMPARE: no tb log, frame index not cross-checked')
        index_errors += 1
    print('VIDEO_COMPARE: variant=%s frames=%d pixels=%d total_mismatches=%d index_errors=%d' % (
        cfg['name'], len(cases), total_pixels, total_mismatches, index_errors
    ))
    if total_mismatches != 0 or index_errors != 0:
        print('VIDEO_COMPARE: FAIL')
        return 1
    print('VIDEO_COMPARE: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
