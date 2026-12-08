#!/usr/bin/env python3
"""Pick RTL capture timestamps for the hero-insert schedule.

Writes test/out/cases.txt with lines "ticks expected_kf_song expected_rom_kf".
Ticks are RTL song ticks (tb_video.v runs one clock per tick).  The cases cover
the four original song times, regular keyframe boundaries (one tick before and
at the boundary), and for the first, the last, the shortest and two back-to-back
heroes the ticks around their start and end switch points, plus one tick in the
middle of each of those heroes.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom as gv  # noqa: E402


def main():
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)
    tpk = params['ticks_per_kf']
    picks = [0, 168000, 348000, 720000, 1452000]
    for k in (1, 2, 65, 130):
        picks += [k * tpk - 1, k * tpk]
    hs = params.get('heroes')
    if hs:
        sw = hs['switch_ticks']
        n = len(sw)
        chosen = {0, n - 1, min(range(n), key=lambda i: sw[i][1] - sw[i][0])}
        b2b = [i for i in range(n - 1) if sw[i][1] == sw[i + 1][0]]
        chosen |= set(b2b[:2])
        chosen |= {i + 1 for i in b2b[:2]}
        for i in sorted(chosen):
            s, e = sw[i]
            picks += [s - 1, s, s + 1, (s + e) // 2, e - 1, e, e + 1]
    cases = []
    for t in sorted(set(max(0, int(t)) for t in picks)):
        cases.append((t, gv.kf_song_for_ticks(params, t), gv.kf_index_for_ticks(params, t)))
    os.makedirs(os.path.join(ROOT, 'test', 'out'), exist_ok=True)
    with open(os.path.join(ROOT, 'test', 'out', 'cases.txt'), 'w') as f:
        for c in cases:
            f.write('%d %d %d\n' % c)
    print('CASES: %d (%d keyframes, %d heroes)' % (len(cases), params['keyframes'], len(hs['switch_ticks']) if hs else 0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
