#!/usr/bin/env python3
# cleanup batch: every frame without a signed-off chip (own, or the chip of the frame its picture repeats)
# -> batches/NNN.json as ranges of at most MAXLEN consecutive frames (warm start works inside a range)
# usage: sweep.py chips.csv masks/index.csv NNN [--dry]
import csv, json, sys
chips, index, n = sys.argv[1], sys.argv[2], int(sys.argv[3]); MAXLEN = 8
rows = list(csv.DictReader(open(chips)))
have = {int(r['frame']) for r in rows if r['chip_frame'] != '' and int(r['chip_frame']) == int(r['frame'])}
rep = {int(r['frame']): int(r['rep']) for r in csv.DictReader(open(index))}
miss = [int(r['frame']) for r in rows if r['chip_frame'] == '' and rep.get(int(r['frame'])) not in have]
ranges = []
for f in miss:
    if ranges and f == ranges[-1][1] + 1 and ranges[-1][1] - ranges[-1][0] + 1 < MAXLEN: ranges[-1][1] = f
    else: ranges.append([f, f])
print('missing', len(miss), 'frames in', len(ranges), 'ranges')
if '--dry' not in sys.argv:
    json.dump({'batch': n, 'ranges': ranges}, open('batches/%03d.json' % n, 'w')); print('wrote batches/%03d.json' % n)
