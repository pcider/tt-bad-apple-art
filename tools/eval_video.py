#!/usr/bin/env python3
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_transform as gt

SRC_BIN = os.path.join(ROOT, '.scratch', 'study', 'badapple80x60.bin')
TICK_HZ_HW = 25175000.0 / 2098.0
N_MOMENTS = 6572


def axis_map(n_dst):
    out = []
    for j in range(n_dst):
        a, b = 8 * j, 8 * j + 8
        out.append([(i, min(b, 10 * (i + 1)) - max(a, 10 * i))
                    for i in range(a // 10, (b - 1) // 10 + 1)])
    return out


def load_source(path=SRC_BIN):
    with open(path, 'rb') as f:
        raw = f.read()
    n_src = len(raw) // 600
    ints = [int.from_bytes(raw[i * 600:(i + 1) * 600], 'big') for i in range(n_src)]
    return raw, n_src, ints


def load_json_or_variant(spec):
    if os.path.isfile(spec):
        with open(spec) as f:
            d = json.load(f)
        cfg = dict(d['config'])
        cfg['name'] = d.get('variant', os.path.splitext(os.path.basename(spec))[0])
        t, um, vm = cfg['t_blk'], cfg['u_modes'], cfg['v_modes']
        q = []
        for row in d['q']:
            q.append([[[row[(wt * um + u) * vm + v] for v in range(vm)]
                       for u in range(um)] for wt in range(t)])
        return cfg, q
    return gt.load_variant(spec)


def count_nz(q):
    return sum(1 for g in q for wt in g for u in wt for c in u if c != 0)


def build_chip_bits(cfg, q):
    bs = gt.Basis(cfg)
    xmap, ymap = axis_map(80), axis_map(60)
    ramp = cfg['ramp_shift']
    hard_bits = []
    soft_bits = []
    for fr in range(cfg['frames']):
        fld, _, _ = gt.recon_frame(cfg, q, fr, bs)
        vh = 0
        vs = 0
        for y in range(60):
            yp = ymap[y]
            for x in range(80):
                xp = xmap[x]
                sh = 0
                ss = 0
                for yi, yw in yp:
                    frow = fld[yi]
                    for xi, xw in xp:
                        w = yw * xw
                        v = frow[xi]
                        if v >= 0:
                            sh += w
                        lvl = min(12, max(0, (v >> ramp) + 6))
                        ss += w * lvl
                vh = (vh << 1) | (1 if sh >= 32 else 0)
                vs = (vs << 1) | (1 if ss >= 384 else 0)
        hard_bits.append(vh)
        soft_bits.append(vs)
    return hard_bits, soft_bits


def summarize(accs):
    n = len(accs)
    s = sorted(accs)
    k10 = max(1, n // 10)
    return {
        'n': n,
        'mean': sum(accs) / n,
        'p10': s[n // 10],
        'bot10_avg': sum(s[:k10]) / k10,
        'worst': s[0],
    }


def evaluate(cfg, q, src_ints=None):
    if src_ints is None:
        _, n_src, src_ints = load_source()
    else:
        n_src = len(src_ints)
    hard_bits, soft_bits = build_chip_bits(cfg, q)
    tpf = gt.ticks_per_frame(cfg)
    src_fps = n_src / gt.SONG_S
    n_fr = cfg['frames']

    res = {}
    for mode, bits in (('hard', hard_bits), ('soft', soft_bits)):
        all_acc = []
        win_acc = []
        for k in range(N_MOMENTS):
            t = k / 30.0
            s_idx = min(n_src - 1, int(t * src_fps))
            fr = min(n_fr - 1, int(t * TICK_HZ_HW) // tpf)
            a = (4800 - (src_ints[s_idx] ^ bits[fr]).bit_count()) / 48.0
            all_acc.append(a)
            if 55.0 <= t < 80.0:
                win_acc.append(a)
        res[mode] = {'all': summarize(all_acc), 'win': summarize(win_acc)}

    w = gt.rtl_widths(cfg, q)
    res['nz'] = count_nz(q)
    res['widths'] = w
    return res


def format_stats(label, st):
    return '%-18s mean %5.2f%%  p10 %5.2f%%  bot10_avg %5.2f%%  worst %5.2f%% (n=%d)' % (
        label, st['mean'], st['p10'], st['bot10_avg'], st['worst'], st['n'])


def main():
    p = argparse.ArgumentParser(description='Exact per-moment accuracy harness for transform video variants.')
    p.add_argument('variants', nargs='+', help='Variant names or JSON paths')
    p.add_argument('--soft', action='store_true', help='Also print soft-mode area-threshold stats')
    a = p.parse_args()
    _, _, src_ints = load_source()
    for spec in a.variants:
        cfg, q = load_json_or_variant(spec)
        r = evaluate(cfg, q, src_ints)
        w = r['widths']
        print('=== %s (nz=%d, R=%db [%d..%d], acc=%db [%d..%d]) ===' % (
            cfg['name'], r['nz'], w['rw'], w['r_lo'], w['r_hi'], w['aw'], w['f_lo'], w['f_hi']))
        print('  ' + format_stats('hard full', r['hard']['all']))
        print('  ' + format_stats('hard 55-80s', r['hard']['win']))
        if a.soft:
            print('  ' + format_stats('soft full', r['soft']['all']))
            print('  ' + format_stats('soft 55-80s', r['soft']['win']))


if __name__ == '__main__':
    main()
