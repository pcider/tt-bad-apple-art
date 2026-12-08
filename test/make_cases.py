#!/usr/bin/env python3
"""Pick RTL capture timestamps for the segment-scheduled video ROM.

Writes test/out/cases.txt with lines "ticks expected_seg expected_frame".
The cases cover the start, the first short moment, the shortest (one moment)
segments at their start, one tick in, and the first tick after they end, a
mid-song point, a long hold, the last segment, and the song end where the
schedule has run out.  Ticks are RTL song ticks: segment boundaries fire
lead_ticks before their moment boundary (see tools/gen_seg_rom.py).
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_seg_rom  # noqa: E402


def main():
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)

    starts = params['starts']
    durs = params['durations']
    frame_ids = params['frame_ids']
    num = params['moment_num']
    den = params['moment_den']
    moments = params['moments']

    lead = params['lead_ticks']

    def tick_of_moment(k):
        # Song tick at which the RTL enters moment k (boundaries fire `lead` ticks early).
        return max(0, (int(k) * num) // den - lead)

    def seg_for_tick(t):
        return gen_seg_rom.segment_for_tick(params, t)

    seg_start = [tick_of_moment(s) for s in starts]
    seg_end = [tick_of_moment(s + d) - 1 for s, d in zip(starts, durs)]
    schedule_end = tick_of_moment(moments)

    picks = []

    def add(t, why):
        t = int(t)
        if t < 0:
            t = 0
        picks.append((t, why))

    add(0, 'start')
    add(tick_of_moment(1), 'after-first-short-moment')
    add(tick_of_moment(62) - 1, 'before-short-moment-62')
    add(tick_of_moment(62), 'short-moment-62')
    add(tick_of_moment(62) + 1, 'after-short-moment-62')

    short_segs = [j for j, d in enumerate(durs) if d == 1]
    for j in short_segs[:4]:
        add(seg_start[j], 'one-moment-start-%d' % j)
        add(seg_start[j] + 1, 'one-moment-tick-%d' % j)
        add(seg_end[j] + 1, 'after-one-moment-%d' % j)

    # A one-moment segment that starts on a 399-tick moment pins both the
    # one-moment run and the fractional moment boundary (segment 147 in the
    # 56-frame design).  Fall back to the shortest segment if there is none.
    def moment_ticks(k):
        return (int(k + 1) * num) // den - (int(k) * num) // den

    pinned = [j for j, (s, d) in enumerate(zip(starts, durs))
              if d == 1 and moment_ticks(s) == 399]
    if pinned:
        pin = pinned[0]
    else:
        pin = min(range(len(durs)), key=lambda j: (durs[j], j))
    for j in (min(18, len(durs) - 1), pin):
        add(seg_start[j] - 1, 'before-short-start-%d' % j)
        add(seg_start[j], 'short-start-%d' % j)
        add(seg_start[j] + 1, 'short-start-tick-%d' % j)
    add(seg_end[pin], 'last-tick-one-moment-%d' % pin)
    add(seg_end[pin] + 1, 'after-one-moment-%d' % pin)

    long_seg = max(range(len(durs)), key=lambda j: durs[j])
    add((seg_start[long_seg] + seg_end[long_seg]) // 2, 'long-hold-%d' % long_seg)
    add(1200000, 'mid-song')
    add(seg_start[-1], 'last-segment-start')
    add(tick_of_moment(moments - 1), 'last-moment-start')
    add(schedule_end, 'schedule-end')
    add(schedule_end + 20, 'post-schedule')

    seen = set()
    cases = []
    for t, why in sorted(picks):
        if t in seen:
            continue
        seen.add(t)
        seg = seg_for_tick(t)
        cases.append((t, seg, frame_ids[seg]))
    os.makedirs(os.path.join(ROOT, 'test', 'out'), exist_ok=True)
    with open(os.path.join(ROOT, 'test', 'out', 'cases.txt'), 'w') as f:
        for t, seg, fid in cases:
            f.write('%d %d %d\n' % (t, seg, fid))
    for t, seg, fid in cases:
        print('CASE t=%d seg=%d frame=%d' % (t, seg, fid))
    print('CASES: %d (schedule %d segments, %d moments, end tick %d)'
          % (len(cases), len(durs), moments, schedule_end))
    return 0


if __name__ == '__main__':
    sys.exit(main())
