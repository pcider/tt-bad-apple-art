#!/usr/bin/env python3
# Exact clock-level model of when each half-frame reaches the screen at the
# real 2098 song divider (test/timing/timing_main.cpp checks the RTL against
# it for the first switches; the whole song is too slow to simulate).
#   song tick n is the posedge at clock 2098 * n after reset (song_div wraps
#   at 2097), and kf_song becomes h at tick floor(h * 20067 / 2) - lead;
#   rom_kf latches kf_song at the posedge where vy == 522, hx == 0, at clock
#   417601 + 420000 * k, and that frame starts on screen 2400 clocks later.
# Usage: switch_model.py [rtl_log]  (compares the RTL lines if a log is given)
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIV = 2098
FRAME = 800 * 525
LATCH0 = 522 * 800 + 1
TO_SCREEN = (525 - 522) * 800


def main():
    p = json.load(open(os.path.join(ROOT, 'tools', 'video_params.json')))
    tpk, lead, n = p['ticks_per_kf'], p['lead_ticks'], p['half_frames']
    start = lambda h: (h * tpk) // 2
    d = {}
    for h in range(1, n):
        c_tick = DIV * (start(h) - lead)
        k = (c_tick - LATCH0) // FRAME + 1
        c_screen = LATCH0 + FRAME * k + TO_SCREEN
        d[h] = c_screen / DIV - start(h)
    lo, hi = min(d.values()), max(d.values())
    late = [h for h in d if d[h] > 0]
    print('MODEL: lead %d ticks, %d switches, new half-frame on screen %+.1f to %+.1f ticks (%+.1f to %+.1f ms) from its boundary, %d late' % (
        lead, len(d), lo, hi, lo / 12.0, hi / 12.0, len(late)))
    errors = len(late)
    if len(sys.argv) > 1:
        checked = 0
        for ln in open(sys.argv[1]):
            m = re.match(r'half-frame\s+(\d+): on screen at tick\s+([\d.]+), boundary\s+(\d+),\s+([+-][\d.]+) ticks', ln)
            if m:
                h, rtl_d = int(m.group(1)), float(m.group(4))
                checked += 1
                if abs(rtl_d - d[h]) > 0.1:
                    print('MODEL: half-frame %d RTL %+.1f, model %+.1f' % (h, rtl_d, d[h]))
                    errors += 1
        print('MODEL: %d RTL switches compared' % checked)
        if checked == 0:
            errors += 1
    print('MODEL: %s' % ('FAIL' if errors else 'PASS'))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
