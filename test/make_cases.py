#!/usr/bin/env python3
"""Pick RTL capture timestamps for the cut-timed keyframe schedule.

Writes test/out/cases.txt with lines "ticks expected_seg expected_frame".
The cases cover the start, the first short (399-tick) moment, the shortest
segments at their first tick, one tick before and one tick in, the last tick
of a short segment and the first tick after it, a long hold, a mid-song
point, the last segment and the song end where the schedule has run out.
Ticks are RTL song ticks: segment boundaries fire lead_ticks before their
moment boundary (see tools/gen_video_rom.py, moment_mode).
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
    durs = gv.durations_for_params(params)
    fids = gv.frame_ids_for_params(params)
    starts = []
    acc = 0
    for d in durs:
        starts.append(acc)
        acc += d

    def tick_of_moment(k):
        return gv.rtl_tick_of_moment(params, k)

    seg_start = [tick_of_moment(s) for s in starts]
    seg_end = [tick_of_moment(s + d) - 1 for s, d in zip(starts, durs)]
    schedule_end = tick_of_moment(gv.N_MOMENTS)

    picks = [0, tick_of_moment(1), 1200000, seg_start[-1], tick_of_moment(gv.N_MOMENTS - 1),
             schedule_end, schedule_end + 20]
    order = sorted(range(1, len(durs)), key=lambda j: (durs[j], j))
    for j in order[:4]:
        picks += [seg_start[j] - 1, seg_start[j], seg_start[j] + 1, seg_end[j], seg_end[j] + 1]
    # a boundary that lands on a 399-tick moment
    for j in range(1, len(durs)):
        k = starts[j]
        if tick_of_moment(k) - tick_of_moment(k - 1) == 399:
            picks += [seg_start[j] - 1, seg_start[j]]
            break
    long_j = max(range(len(durs)), key=lambda j: durs[j])
    picks.append((seg_start[long_j] + seg_end[long_j]) // 2)

    cases = []
    for t in sorted(set(max(0, int(t)) for t in picks)):
        seg = gv.segment_for_ticks(params, t)
        cases.append((t, seg, fids[seg]))
    os.makedirs(os.path.join(ROOT, 'test', 'out'), exist_ok=True)
    with open(os.path.join(ROOT, 'test', 'out', 'cases.txt'), 'w') as f:
        for t, seg, fid in cases:
            f.write('%d %d %d\n' % (t, seg, fid))
    for t, seg, fid in cases:
        print('CASE t=%d seg=%d frame=%d' % (t, seg, fid))
    print('CASES: %d (schedule %d segments, %d stored pictures, end tick %d)'
          % (len(cases), len(durs), params['keyframes'], schedule_end))
    return 0


if __name__ == '__main__':
    sys.exit(main())
