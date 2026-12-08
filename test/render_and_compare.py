#!/usr/bin/env python3
# Converts raw 640x480 monochrome frames from tb_video.v into PNGs using only
# Python stdlib (zlib + struct) and compares them pixel-exact against the
# reference renderer in tools/gen_video_rom.py.  Every case (test/out/cases.txt,
# from test/make_cases.py) must also show the expected keyframe and the expected
# latched picture index (regular keyframe or hero insert).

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
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)
    cases = []
    with open(os.path.join(ROOT, 'test', 'out', 'cases.txt')) as f:
        for line in f:
            p = line.split()
            if len(p) == 3:
                cases.append(tuple(int(x) for x in p))
    observed = {}
    with open(os.path.join(ROOT, 'test', 'out', 'observed.txt')) as f:
        for line in f:
            p = line.split()
            if len(p) >= 4:
                observed[int(p[0])] = tuple(int(x) for x in p[1:4])

    total_mism = 0
    total_px = 0
    bad = 0
    heroes_seen = set()
    for ticks, exp_kf, exp_rom in cases:
        name = 't%d' % ticks
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        with open(raw_path, 'rb') as f:
            sim = f.read()
        if len(sim) != 640 * 480:
            raise SystemExit('unexpected raw size for %s: %d' % (name, len(sim)))
        kf_song, hero_on, rom_kf = observed.get(ticks, (-1, -1, -1))
        sim_rows = [sim[y * 640:(y + 1) * 640] for y in range(480)]
        write_gray_png(os.path.join(ROOT, 'test', 'out', name + '.png'), 640, 480, sim_rows)
        ref_rows = gen_video_rom.render_vga_frame_from_params(params, exp_rom)
        mism = 0
        for y in range(480):
            if sim_rows[y] != ref_rows[y]:
                mism += sum(1 for x in range(640) if sim_rows[y][x] != ref_rows[y][x])
        total_mism += mism
        total_px += 640 * 480
        ok = kf_song == exp_kf and rom_kf == exp_rom and mism == 0
        if hero_on:
            heroes_seen.add(rom_kf)
        bad += 0 if ok else 1
        print('FRAME %-10s t=%8d kf=%3d hero_on=%d rom_kf=%3d expected=%3d/%3d mismatches=%d %s'
              % (name, ticks, kf_song, hero_on, rom_kf, exp_kf, exp_rom, mism, 'OK' if ok else 'FAIL'))

    print('VIDEO_COMPARE: frames=%d pixels=%d total_mismatches=%d bad_index=%d heroes_shown=%d'
          % (len(cases), total_px, total_mism, bad, len(heroes_seen)))
    if total_mism == 0 and bad == 0:
        print('VIDEO_COMPARE: PASS')
        return 0
    print('VIDEO_COMPARE: FAIL')
    return 1


if __name__ == '__main__':
    sys.exit(main())
