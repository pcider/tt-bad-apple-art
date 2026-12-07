#!/usr/bin/env python3
"""Compare captured 640x480 frames with the cut-timed Python reference renderer.

Reads test/out/cases.txt ("ticks expected_seg expected_frame") and
test/out/observed.txt ("ticks seg frame rom_kf"), then checks each raw frame
bit-exactly against tools/gen_video_rom.render_vga_frame_from_params at the
stored picture of the segment the RTL reached.  It also checks that the segment, the loaded frame
id and the vertical-blank latched frame id all equal the scheduled values.
"""

import json
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom  # noqa: E402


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


def read_cases(path):
    out = []
    with open(path) as f:
        for line in f:
            p = line.split()
            if len(p) == 3:
                out.append((int(p[0]), int(p[1]), int(p[2])))
    return out


def main():
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)
    cases = read_cases(os.path.join(ROOT, 'test', 'out', 'cases.txt'))
    observed = {}
    with open(os.path.join(ROOT, 'test', 'out', 'observed.txt')) as f:
        for line in f:
            p = line.split()
            if len(p) >= 4:
                observed[int(p[0])] = (int(p[1]), int(p[2]), int(p[3]))

    total_mism = 0
    total_px = 0
    bad_index = 0
    for ticks, exp_seg, exp_frame in cases:
        name = 't%d' % ticks
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        png_path = os.path.join(ROOT, 'test', 'out', name + '.png')
        with open(raw_path, 'rb') as f:
            sim = f.read()
        if len(sim) != 640 * 480:
            raise SystemExit('unexpected raw size for %s: %d' % (name, len(sim)))

        got_seg, got_frame, rom_kf = observed.get(ticks, (-1, -1, -1))
        sim_rows = [sim[y * 640:(y + 1) * 640] for y in range(480)]
        write_gray_png(png_path, 640, 480, sim_rows)
        ref_rows = gen_video_rom.render_vga_frame_from_params(params, got_frame)
        mism = 0
        for y in range(480):
            if sim_rows[y] != ref_rows[y]:
                sr = sim_rows[y]
                rr = ref_rows[y]
                for x in range(640):
                    if sr[x] != rr[x]:
                        mism += 1
        total_mism += mism
        total_px += 640 * 480
        ok = (got_seg == exp_seg and got_frame == exp_frame and
              rom_kf == exp_frame and mism == 0)
        if not ok:
            bad_index += 1
        print('FRAME %-26s t=%8d seg=%3d frame=%2d rom_kf=%2d expected=%3d/%2d mismatches=%d %s'
              % (name, ticks, got_seg, got_frame, rom_kf, exp_seg, exp_frame,
                 mism, 'OK' if ok else 'FAIL'))

    print('VIDEO_COMPARE: frames=%d pixels=%d total_mismatches=%d bad_index=%d'
          % (len(cases), total_px, total_mism, bad_index))
    if total_mism == 0 and bad_index == 0:
        print('VIDEO_COMPARE: PASS')
        return 0
    print('VIDEO_COMPARE: FAIL')
    return 1


if __name__ == '__main__':
    sys.exit(main())
