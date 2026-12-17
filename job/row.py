#!/usr/bin/env python3
# one stats row of a finished frame: usage row.py <frame> <run dir> -> <run dir>/row.json
import csv, json, os, re, sys
import klayout.rdb as rdb
f, O = int(sys.argv[1]), sys.argv[2]; M = O + '/m4'
rd = lambda p: open(p, errors='replace').read() if os.path.exists(p) else ''
def kl(p):
    if not os.path.exists(p): return None
    r = rdb.ReportDatabase(''); r.load(p)
    return {x.name(): x.num_items() for x in r.each_category() if x.num_items()}
g = next(csv.DictReader(open(M + '/gen_results.csv'))); c = next(csv.DictReader(open(M + '/conn.csv')))
fu, an = kl(M + '/full.full.xml'), kl(M + '/full.ant.xml'); md = re.findall(r'MAGIC_DRC (\d+)', rd(M + '/lvs/drc.log'))
ws = lambda p: {'%s_%s' % (k, n): round(float(v) * 1e9, 3) for k, a, b in re.findall(r'WS (\w+) setup (\S+) hold (\S+)', rd(p)) for n, v in (('setup', a), ('hold', b))}
r = dict(frame=f, **json.load(open(O + '/route.json'))); a, b = ws(M + '/sta/chip.sta.log'), ws(M + '/sta/m4.sta.log')
r.update(drt_iters=len(rd(O + '/r/trajectory.txt').split('\n')[0].split()), rerouted=int(g['nets_rerouted']), m4_fallback=int(g['fallback']), m4_wl_um=float(g['wl_um']), art_um2=float(g['art_area_um2']), white_pct=float(g['white_pct']),
         conn=c['result'], magic_drc=int(md[-1]) if md else None, lvs='Circuits match uniquely' in rd(M + '/lvs/lvs.rpt') + rd(M + '/lvs/lvs.log'), klayout=fu, antenna=an,
         **{'chip_' + k: v for k, v in a.items()}, **{'m4_' + k: v for k, v in b.items()}, **{'t_' + l.split()[0]: int(l.split()[1]) for l in rd(O + '/times.txt').splitlines()})
# the canvas itself fails these four density rules, so they do not count against a frame
r['pass'] = r['conn'] == 'PASS' and r['magic_drc'] == 0 and r['lvs'] and fu is not None and set(fu) <= {'M2.4', 'M4.4', 'M5.4', 'MT.3'} and an == {} and b.get('tt_setup', -1) >= 0 and b.get('tt_hold', -1) >= 0 and b.get('ss_hold', -1) >= 0
json.dump(r, open(O + '/row.json', 'w'))
json.dump({k: r[k] for k in ('frame', 'pass', 'conn', 'magic_drc', 'lvs', 'klayout', 'antenna') if k in r} | {k: v for k, v in r.items() if k.startswith(('chip_', 'm4_tt', 'm4_ss'))}, open(O + '/signoff.json', 'w'), indent=1)
open(O + '/row.txt', 'w').write('fallback %s ss %s->%s kl %s' % (r['m4_fallback'], a.get('ss_setup'), b.get('ss_setup'), ' '.join(sorted(fu or {})) or None))
