#!/usr/bin/env python3
# detailed-route watchdog on a log file (same rules as route/watch.py, no docker). Time box counts 5 s ticks, so time spent
# frozen by a thermal pause does not count. usage: watchlog.py <log> <pid> <trajectory> [box s] -> exit 0 ended, 3 stopped
import os, re, signal, sys, time
ENV = [3699, 2351, 2289, 1738, 1356, 1326, 1187, 1142, 1066, 955, 641, 603, 547, 483, 479, 478, 442, 781, 184, 116, 91, 36, 8, 8, 8, 8, 4, 4, 0]
log, pid, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]; box = int(sys.argv[4]) if len(sys.argv) > 4 else 3600
def alive():
    try: return open('/proc/%d/stat' % pid).read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError: return False
def judge(t):
    best, since = None, 0
    # only the main pass is judged; polish and antenna passes start again from a few violations
    v = [int(x) for x in re.findall(r'Number of violations = (\d+)', t.split('TT drt_main')[0])]
    for k, n in enumerate(v):
        if best is None or n < best: best, since = n, 0
        else: since += 1
        if n > max(60 if k < 21 else 400, 3 * ENV[min(k, len(ENV) - 1)]) and not 17 <= k <= 20: return v, 'iter %d: %d > 3x canvas' % (k, n)
        if since >= 8 and best > 10: return v, 'iter %d: stalled at %d' % (k, best)
    return v, ''
a = 0
while True:
    up = alive(); t = open(log, errors='replace').read() if os.path.exists(log) else ''; v, why = judge(t)
    if not why and a > box: why = 'time box %d s' % box
    open(out, 'w').write(' '.join(map(str, v)) + ('\nSTOPPED ' + why if why and up else '') + '\n')
    if not up: sys.exit(0)
    if why: os.kill(pid, signal.SIGKILL); sys.exit(3)
    time.sleep(5); a += 5
