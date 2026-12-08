#!/usr/bin/env python3
"""Compare captured 640x480 frames with the Python reference renderer.

Reads test/out/cases.txt (name ticks expected_kf) and test/out/observed.txt
(name kf_song expected_kf), then checks each raw frame bit-exactly against
tools/gen_video_rom.render_vga_frame_from_params at the observed keyframe.
Also checks that the observed keyframe equals the scheduled one, which proves
the per-frame duration table in RTL.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom  # noqa: E402


def read_cases(path):
    out = []
    with open(path) as f:
        for line in f:
            p = line.split()
            if len(p) == 2:
                out.append((int(p[0]), int(p[1])))
    return out


def main():
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)
    cases = read_cases(os.path.join(ROOT, 'test', 'out', 'cases.txt'))
    observed = {}
    with open(os.path.join(ROOT, 'test', 'out', 'observed.txt')) as f:
        for line in f:
            p = line.split()
            if len(p) >= 2:
                observed[int(p[0])] = int(p[1])

    total_mism = 0
    total_px = 0
    bad_kf = 0
    for ticks, exp_kf in cases:
        name = 't%d' % ticks
        raw_path = os.path.join(ROOT, 'test', 'out', name + '.raw')
        with open(raw_path, 'rb') as f:
            sim = f.read()
        if len(sim) != 640 * 480:
            raise SystemExit('unexpected raw size for %s: %d' % (name, len(sim)))
        got_kf = observed.get(ticks, -1)
        ref = b''.join(gen_video_rom.render_vga_frame_from_params(params, got_kf))
        mism = sum(a != b for a, b in zip(sim, ref))
        total_mism += mism
        total_px += 640 * 480
        kf_ok = (got_kf == exp_kf)
        if not kf_ok:
            bad_kf += 1
        print('FRAME %-34s t=%8d kf=%3d expected=%3d mismatches=%d %s' % (
            os.path.basename(name), ticks, got_kf, exp_kf, mism, 'OK' if (mism == 0 and kf_ok) else 'FAIL'))

    print('VIDEO_COMPARE: frames=%d pixels=%d total_mismatches=%d kf_mismatches=%d' % (
        len(cases), total_px, total_mism, bad_kf))
    if total_mism == 0 and bad_kf == 0:
        print('VIDEO_COMPARE: PASS')
        return 0
    print('VIDEO_COMPARE: FAIL')
    return 1


if __name__ == '__main__':
    sys.exit(main())
