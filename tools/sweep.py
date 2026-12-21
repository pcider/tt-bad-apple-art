#!/usr/bin/env python3
# cleanup batch: every frame without a signed-off chip (own, or the chip of the frame its picture repeats)
# -> batches/NNN.json as ranges of at most MAXLEN consecutive frames (warm start works inside a range)
# Ranges are dealt round-robin into SPLIT batches NNN, NNN+1, ... (a run's matrix holds at most 256 jobs).
# usage: [MAXLEN=8] [SPLIT=1] sweep.py chips.csv masks/index.csv NNN [--dry]
import csv, json, os, sys
chips, index, n = sys.argv[1], sys.argv[2], int(sys.argv[3]); MAXLEN = int(os.environ.get('MAXLEN', 8)); SPLIT = int(os.environ.get('SPLIT', 1))
rows = list(csv.DictReader(open(chips)))
have = {int(r['frame']) for r in rows if r['chip_frame'] != '' and int(r['chip_frame']) == int(r['frame'])}
rep = {int(r['frame']): int(r['rep']) for r in csv.DictReader(open(index))}
miss = [int(r['frame']) for r in rows if r['chip_frame'] == '' and rep.get(int(r['frame'])) not in have]
ranges = []
for f in miss:
    if ranges and f == ranges[-1][1] + 1 and ranges[-1][1] - ranges[-1][0] + 1 < MAXLEN: ranges[-1][1] = f
    else: ranges.append([f, f])
print('missing', len(miss), 'frames in', len(ranges), 'ranges')
for k in range(SPLIT):
    part = ranges[k::SPLIT]; print('batch %03d: %d ranges, %d frames' % (n + k, len(part), sum(b - a + 1 for a, b in part)))
    assert len(part) <= 256
    if '--dry' not in sys.argv: json.dump({'batch': n + k, 'ranges': part}, open('batches/%03d.json' % (n + k), 'w'))
