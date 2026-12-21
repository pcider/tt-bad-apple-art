#!/usr/bin/env python3
# farm-index records (idx/farm-batch-NNN/<archive>/...) -> chips.csv for sweep.py: frame, chip_frame.
# A frame has a chip when its sign-off has Magic DRC 0, LVS match, connectivity PASS, no antenna violations and both
# renders are in its archive. same_as frames take the chip of the frame they repeat. Later batches win.
# usage: collect_index.py idx_dir chips.csv
import csv, glob, json, os, re, sys
root, out = sys.argv[1], sys.argv[2]; LAST = 6571
chip, same = set(), {}
for a in sorted(glob.glob(root + '/farm-batch-*/*/')):
    names = set(open(a + 'names.txt').read().split())
    for s in glob.glob(a + '**/signoff.json', recursive=True):
        d = os.path.dirname(s); f = int(re.search(r'f(\d{5})$', d).group(1)); k = os.path.relpath(d, a)
        try: j = json.load(open(s))
        except Exception: continue
        pngs = all(any(n.rstrip('/').endswith(k + '/' + p) for n in names) for p in ('delayered.png', 'metal.png'))
        if j.get('magic_drc') == 0 and j.get('lvs') is True and j.get('conn') == 'PASS' and not j.get('antenna') and pngs: chip.add(f)
    for s in glob.glob(a + '**/same_as.txt', recursive=True):
        f = int(re.search(r'f(\d{5})', os.path.dirname(s)).group(1)); same[f] = int(open(s).read().split()[0])
rows = []
for f in range(LAST + 1):
    c = f if f in chip else (same[f] if f in same and same[f] in chip else '')
    rows.append({'frame': f, 'chip_frame': c})
w = csv.DictWriter(open(out, 'w', newline=''), fieldnames=['frame', 'chip_frame']); w.writeheader(); w.writerows(rows)
print('frames with a chip', sum(1 for r in rows if r['chip_frame'] != ''), '/', LAST + 1, ' distinct chips', len(chip))
