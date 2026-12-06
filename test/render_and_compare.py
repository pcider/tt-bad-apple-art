#!/usr/bin/env python3
# Converts raw 640x480 monochrome frames from tb_video.v into PNGs using only
# Python stdlib (zlib + struct) and compares them pixel-exact against the
# reference renderer in tools/gen_video_rom.py.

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

    base_cases = [
        ('frame_014s', 168000),
        ('frame_029s', 348000),
        ('frame_056s', 672000),
        ('frame_060s', 720000),
        ('frame_065s', 780000),
        ('frame_121s', 1452000),
    ]
    cases = []
    for base, song_ticks in base_cases:
        cases.append((base, song_ticks, False, 0))
        cases.append((base + '_odd', song_ticks, False, 1))
        cases.append((base + '_hard', song_ticks, True, 0))

    total_mismatches = 0
    total_pixels = 0

    for name, song_ticks, hard_edges, frame_odd in cases:
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        png_path = os.path.join(ROOT, 'test', 'out', name + '.png')
        with open(raw_path, 'rb') as f:
            sim_bytes = f.read()
        if len(sim_bytes) != 640 * 480:
            raise ValueError('unexpected raw size for %s: %d' % (name, len(sim_bytes)))

        sim_rows = [sim_bytes[y * 640:(y + 1) * 640] for y in range(480)]
        write_gray_png(png_path, 640, 480, sim_rows)

        kf_idx = gen_video_rom.kf_index_at_ticks(params, song_ticks)
        ref_rows = gen_video_rom.render_vga_frame_from_params(
            params, kf_idx, hard_edges=hard_edges, frame_odd=frame_odd
        )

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
        print('FRAME %s (t=%.1fs, kf=%d, hard=%d, odd=%d): mismatches=%d -> %s' % (
            name, song_ticks / 12000.0, kf_idx, int(hard_edges), frame_odd, mismatches, png_path
        ))

    print('VIDEO_COMPARE: frames=%d pixels=%d total_mismatches=%d' % (
        len(cases), total_pixels, total_mismatches
    ))
    if total_mismatches != 0:
        print('VIDEO_COMPARE: FAIL')
        return 1
    print('VIDEO_COMPARE: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
