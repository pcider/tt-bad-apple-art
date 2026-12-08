#!/usr/bin/env python3
"""Pick RTL capture timestamps for the current scheduled video ROM.

Writes test/out/cases.txt with lines "name ticks expected_kf".  The first
few 1/30 s frames are probed at their first tick, near their last tick and
at the first tick of the following frame, so the per-frame duration table is
checked around the shortest cuts.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom  # noqa: E402


def main():
    with open(os.path.join(ROOT, 'tools', 'video_params.json')) as f:
        params = json.load(f)
    durs = params.get('durations_units')
    if not durs:
        raise SystemExit('video_params.json has no durations_units schedule')
    ends = []
    acc = 0
    for d in durs:
        acc += int(d) * 400
        ends.append(acc)
    starts = [0] + ends[:-1]
    total = ends[-1]

    def kf(t):
        t = int(t)
        for i, e in enumerate(ends):
            if t < e:
                return i
        return len(ends) - 1

    picks = []

    def add(t, why):
        t = max(0, min(total + 39, int(t)))
        picks.append((t, why))

    add(0, 'start')
    short = [k for k, d in enumerate(durs) if d == 1]
    for k in short[:3]:
        add(starts[k], 'short-start-%d' % k)
        add(starts[k] + 1, 'short+1-%d' % k)
        add(starts[k] + 399, 'short-last-%d' % k)
        add(starts[k] + 400, 'after-short-%d' % k)
    long_k = max(range(len(durs)), key=lambda i: durs[i])
    add(starts[long_k] + 200, 'long-hold-%d' % long_k)
    add(ends[-1] - 1, 'last-frame')
    add(ends[-1] + 20, 'post-schedule')
    add(1200000, 'mid-song')

    seen = set()
    cases = []
    for t, why in sorted(picks):
        if t in seen:
            continue
        seen.add(t)
        cases.append(('t%09d_%s' % (t, why), t, kf(t)))
    os.makedirs(os.path.join(ROOT, 'test', 'out'), exist_ok=True)
    with open(os.path.join(ROOT, 'test', 'out', 'cases.txt'), 'w') as f:
        for name, t, k in cases:
            f.write('%d %d\n' % (t, k))
    for name, t, k in cases:
        print('CASE %s t=%d kf=%d' % (name, t, k))
    print('CASES: %d (duration table %d entries, %d units)' % (len(cases), len(durs), sum(durs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
