#!/usr/bin/env python3
# all stats rows of an output dir -> <out>/stats.csv. usage: collect.py <out dir>
import csv, glob, json, os, sys
o = sys.argv[1]; rows = []
for d in sorted(glob.glob(o + '/f[0-9]*')):
    f = int(os.path.basename(d)[1:])
    if os.path.exists(d + '/row.json'): r = json.load(open(d + '/row.json'))
    elif os.path.exists(d + '/same_as.txt'): r = dict(frame=f, same_as=int(open(d + '/same_as.txt').read()))
    else: r = dict(frame=f, failed=open(d + '/FAILED').read().strip()[:200] if os.path.exists(d + '/FAILED') else 'unknown')
    for k in ('klayout', 'antenna'):
        if isinstance(r.get(k), dict): r[k] = ' '.join('%s:%d' % x for x in sorted(r[k].items()))
    rows.append(r)
ks = []
for r in rows: ks += [k for k in r if k not in ks]
with open(o + '/stats.csv', 'w', newline='') as fh: w = csv.DictWriter(fh, fieldnames=ks); w.writeheader(); w.writerows(rows)
