#!/usr/bin/env python3
# farm results (unpacked archives, or the farm-index records with names.txt) -> chips.csv, one row per video frame.
# A frame is a chip when its sign-off has Magic DRC 0, LVS match, connectivity PASS, no antenna violations and both
# renders exist. Later batches override failures of earlier ones; same_as frames show the chip of the frame they
# repeat; frames without a chip show the nearest chip (column shown, chip_frame empty).
# usage: collect.py root chips.csv     (root holds farm-batch-NNN/<archive>/...)
import bisect, csv, glob, json, os, re, sys
R, out = sys.argv[1], sys.argv[2]; LAST = 6571
best, same = {}, {}
def batch(p): return int(re.search(r'farm-batch-(\d+)', p).group(1))
names = {}
for a in sorted(glob.glob(R + '/farm-batch-*/*/'), key=batch):
    b = batch(a); n = os.path.join(a, 'names.txt')
    have = set(x.strip().lstrip('./') for x in open(n)) if os.path.exists(n) else None
    for d in sorted(glob.glob(a + 'f[0-9]*')):
        f = int(os.path.basename(d)[1:]); k = os.path.basename(d)
        if os.path.exists(d + '/same_as.txt'): same[f] = int(open(d + '/same_as.txt').read().split()[0]); continue
        try: s = json.load(open(d + '/signoff.json')); r = json.load(open(d + '/row.json'))
        except Exception: continue
        pngs = all((k + '/' + p in have) if have is not None else os.path.exists(d + '/' + p) for p in ('delayered.png', 'metal.png'))
        ok = s.get('magic_drc') == 0 and s.get('lvs') is True and s.get('conn') == 'PASS' and not s.get('antenna') and pngs
        if ok or f not in best or not best[f]['ok']:
            best[f] = dict(ok=ok, archive=os.path.relpath(a, R), fdir=k, s=s, r=r, batch=b)
chip = {f for f, v in best.items() if v['ok']}; okf = sorted(chip); rows = []; miss = []
for f in range(LAST + 1):
    g = same.get(f, f); c = g if g in chip else None; shown = c
    if c is None:
        miss.append(f); i = bisect.bisect_left(okf, f); cand = okf[max(0, i - 1):i + 1]; shown = min(cand, key=lambda x: abs(x - f))
    v = best[shown]; s, r = v['s'], v['r']
    rows.append(dict(frame=f, chip_frame='' if c is None else c, shown=shown, archive=v['archive'], fdir=v['fdir'], batch=v['batch'],
        magic=s.get('magic_drc', ''), lvs=s.get('lvs', ''), conn=s.get('conn', ''), antenna=len(s.get('antenna') or {}),
        klayout=' '.join(sorted((s.get('klayout') or {}).keys())), tt_setup=s.get('m4_tt_setup', ''), ss_setup=s.get('m4_ss_setup', ''),
        lam=r.get('lambda', ''), start=r.get('start', ''), route=r.get('route', ''), t_route=r.get('t_route_all_tries', ''),
        rerouted=r.get('rerouted', ''), fallback=r.get('m4_fallback', '')))
w = csv.DictWriter(open(out, 'w', newline=''), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print('frames', len(rows), 'with a chip', len(rows) - len(miss), 'distinct chips', len(chip), 'missing', len(miss), miss)
