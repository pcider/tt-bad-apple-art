#!/usr/bin/env python3
# archives a range of video frames uses: one line per archive, "<release>/<archive> <frame dir> <frame dir> ..."
# usage: need.py chips.csv first last
import csv, sys
a, b = int(sys.argv[2]), int(sys.argv[3]); need = {}
for r in csv.DictReader(open(sys.argv[1])):
    if a <= int(r['frame']) <= b: need.setdefault(r['archive'], set()).add(r['fdir'])
for k in sorted(need): print(k, ' '.join(sorted(need[k])))
