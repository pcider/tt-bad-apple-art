#!/usr/bin/env python3
# frames 0..last in ranges of RANGE consecutive frames (one runner job each); ranges spread over the video so early
# batches cover the whole song, BATCH ranges per batch -> batches/NNN.json (batch 000 is the dry run)
import json, os, sys
LAST, RANGE, BATCH, STRIDE = 6571, 25, 40, 7
r = [[a, min(a + RANGE - 1, LAST)] for a in range(0, LAST + 1, RANGE)]
order = [r[i] for s in range(STRIDE) for i in range(s, len(r), STRIDE)]
os.makedirs('batches', exist_ok=True)
for b in range(0, len(order), BATCH):
    n = b // BATCH + 1
    json.dump({'batch': n, 'ranges': order[b:b + BATCH]}, open('batches/%03d.json' % n, 'w'))
print(len(r), 'ranges,', (len(order) + BATCH - 1) // BATCH, 'batches')
