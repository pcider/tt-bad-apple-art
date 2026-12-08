#!/usr/bin/env python3
# Hero frame selection on top of the 131 evenly spaced main-ls64 keyframes (needs numpy).
# The regular keyframes and their 20,067-tick cadence stay exactly as they are; a hero covers a short window
# [a, b) of 1/30 s moments and shows the window consensus of source frames sidx[a] .. sidx[b-1] (5x5 box
# downsample to 16x12, per-pixel majority, ties white, as in gen_video_rom.py), then the regular keyframe returns.
# Scoring is the exact latch-aware metric of make_previews.py: moment k shows the picture latched at vy 522 of
# VGA frame max(1, clk_k // 420000), song tick = clk // 2098, mapped to 80x60 and compared with source frame
# min(6561, int(k/30 * 6562/219.07)).
# Selection: dynamic programme over non-overlapping windows (at least GAP moments apart) maximising the drop of a
# penalty of each moment's accuracy.  Switch ticks: hero h turns on at the first tick of a 2^G-tick block of the
# keyframe tick counter that lies between the latches of moments a-1 and a, and off likewise at b.
# usage: python tools/select_heroes.py K [--penalty sq80] [--lmin 3] [--lmax 50] [--out file.json]
import argparse, json, os, sys, time
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_BIN = os.path.join(ROOT, '.scratch', 'exp', 'fetched', 'badapple80x60.bin')
CACHE = os.path.join(ROOT, '.scratch', 'hero')
NS, NM, SONG_S = 6562, 6572, 219.07
CLK, DIV, VFR, LATCH = 25175000, 2098, 420000, 2400
TPK, NKF = 20067, 131
G_CHOICES = (8, 7, 6)    # switch-tick grid 2^g ticks of kf_tick: the coarsest one that keeps MIN_MARGIN
MIN_MARGIN = 32
GAP = int(os.environ.get("HERO_GAP", "0"))


def load_src():
    raw = np.fromfile(SRC_BIN, np.uint8)
    return np.unpackbits(raw.reshape(NS, 600), axis=1).reshape(NS, 60, 80).astype(np.uint8)


src = load_src()
sidx = np.array([min(NS - 1, int(k / 30 * NS / SONG_S)) for k in range(NM)])
clk = np.array([k * CLK // 30 for k in range(NM + 1)], dtype=np.int64)
latch_tick = ((np.maximum(1, clk // VFR) * VFR - LATCH) // DIV).astype(np.int64)

cnt = src.reshape(NS, 12, 5, 16, 5).sum(axis=(2, 4))
d16 = (cnt * 2 >= 25).astype(np.int32).reshape(NS, 192)
csum = np.zeros((NS + 1, 192), np.int32)
csum[1:] = np.cumsum(d16, axis=0)

yy, xx = np.meshgrid(np.arange(24), np.arange(32), indexing='ij')
ly, lx = yy >> 1, xx >> 1
ny = np.where(yy & 1, np.minimum(ly + 1, 11), np.maximum(ly - 1, 0))
nx = np.where(xx & 1, np.minimum(lx + 1, 15), np.maximum(lx - 1, 0))
I_C, I_H, I_V, I_D = ly * 16 + lx, ly * 16 + nx, ny * 16 + lx, ny * 16 + nx


def ov(nb, bsz, nc, csz):
    a = np.zeros((nb, nc), np.float32)
    for b in range(nb):
        for c in range(nc):
            a[b, c] = max(0, min(b * bsz + bsz, c * csz + csz) - max(b * bsz, c * csz))
    return a


AY, AX = ov(60, 8, 24, 20), ov(80, 8, 32, 20)


def render80(g):
    # g: (U, 192) 0/1 coarse 16x12 (index y*16+x) -> (U, 60, 80) bool as seen through Scale2x and 20x20 cells
    c, h, v, d = g[:, I_C], g[:, I_H], g[:, I_V], g[:, I_D]
    px = np.where((h == v) & (h == d), h, c).astype(np.float32).reshape(-1, 24, 32)
    return np.matmul(np.matmul(AY, px), AX.T) >= 31.5


def pack(b):
    return np.ascontiguousarray(np.packbits(b.reshape(b.shape[0], -1), axis=1)).view(np.uint64)


SM = pack(src[sidx].astype(bool))


def consensus(f0, f1):
    n = (f1 - f0)[:, None]
    return ((csum[f1] - csum[f0]) * 2 >= n).astype(np.int32)


def rows_to_g(rows):
    return np.array([[(r >> x) & 1 for r in rows for x in range(16)]], np.int32)[0]


def g_to_rows(g):
    g = np.asarray(g).reshape(12, 16)
    return [int(sum(int(g[y, x]) << x for x in range(16))) for y in range(12)]


def regular():
    pa = json.load(open(os.path.join(ROOT, 'tools', 'video_params.json')))
    assert pa['keyframes'] == NKF and pa['ticks_per_kf'] == TPK
    reg = np.array([rows_to_g(r) for r in pa['coarse_rows'][:NKF]], np.int32)
    f0 = np.array([(k * NS) // NKF for k in range(NKF)])
    f1 = np.maximum(f0 + 1, np.array([((k + 1) * NS) // NKF for k in range(NKF)]))
    assert (consensus(f0, f1) == reg).all(), 'regular keyframes are not the window consensus'
    return pa, reg


def mismatches(R, ids):
    return np.bitwise_count(R[ids] ^ SM).sum(axis=1).astype(np.int32)


def stats(mm):
    acc = (4800 - mm) / 48.0
    s = np.sort(acc)
    return dict(mean=round(float(acc.mean()), 3), p10=round(float(s[NM // 10]), 3), worst=round(float(s[0]), 3),
                worst_k=int(np.argmin(acc)), below50=int((acc < 50).sum()), below75=int((acc < 75).sum()))


def table(lmax):
    # mmt[a, L-1, j] = mismatches of moment a+j when a hero of length L starts at a (j < L)
    path = os.path.join(CACHE, 'hero_table_%d.npz' % lmax)
    if os.path.exists(path):
        return np.load(path)['mmt']
    t0 = time.time()
    mmt = np.full((NM, lmax, lmax), 4800, np.int16)
    B = 32
    Ls = np.arange(1, lmax + 1)
    for a0 in range(0, NM, B):
        As = np.arange(a0, min(NM, a0 + B))
        aa = np.repeat(As, lmax)
        ll = np.tile(Ls, len(As))
        ok = aa + ll <= NM
        f0 = sidx[aa[ok]]
        f1 = sidx[aa[ok] + ll[ok] - 1] + 1
        g = consensus(f0, f1)
        R = np.zeros((len(aa), 75), np.uint64)
        R[ok] = pack(render80(g))
        R = R.reshape(len(As), lmax, 75)
        for i, a in enumerate(As):
            n = min(lmax, NM - a)
            w = SM[a:a + n]
            mmt[a, :, :n] = np.bitwise_count(R[i][:, None, :] ^ w[None, :, :]).sum(axis=2)
        if a0 % 1024 == 0:
            print('table a %d %.1fs' % (a0, time.time() - t0), flush=True)
    np.savez(path, mmt=mmt)
    return mmt


PENALTIES = {
    # mismatches m (0..4800) -> penalty; accuracy = 100 - m/48
    'sq80': lambda m: np.maximum(0.0, m / 48.0 - 20.0) ** 2,
    'sq75': lambda m: np.maximum(0.0, m / 48.0 - 25.0) ** 2,
    'cube80': lambda m: np.maximum(0.0, m / 48.0 - 20.0) ** 3 / 50.0,
    'lin': lambda m: m / 48.0,
    'steps': lambda m: 100.0 * (m > 2400) + 20.0 * (m > 1200) + np.maximum(0.0, m / 48.0 - 25.0) ** 2 / 10.0,
}


def gains_for(mmt, mm0, pen, lmin, lmax):
    p0 = pen(mm0.astype(np.float64))
    pw = np.zeros((NM, lmax), np.float64)
    for a in range(NM):
        n = min(lmax, NM - a)
        pw[a, :n] = p0[a:a + n]
    ph = pen(mmt.astype(np.float64))
    tri = np.tril(np.ones((lmax, lmax), bool))     # [L-1, j] valid when j < L
    gain = ((pw[:, None, :] - ph) * tri[None]).sum(axis=2)
    for a in range(NM):
        gain[a, NM - a - 1:] = -1e18             # keep b <= NM - 1 (switch-off latch must exist)
    gain[:, :lmin - 1] = -1e18
    return gain


def dp(gain, K, lmax):
    # f[j][p] = best total gain with <= j heroes inside moments [0, p), consecutive heroes GAP moments apart
    f = np.zeros((K + 1, NM + 1))
    arg = np.full((K + 1, NM + 1), -1, np.int64)   # -1: no hero ends at p; else L
    for j in range(1, K + 1):
        best = np.full(NM + 1, -1e18)
        bl = np.full(NM + 1, -1, np.int64)
        for L in range(1, lmax + 1):
            p = np.arange(L, NM + 1)
            a = p - L
            prev = f[j - 1][np.maximum(0, a - GAP)]
            v = prev + gain[a, L - 1]
            m = v > best[p]
            best[p[m]] = v[m]
            bl[p[m]] = L
        fj = np.zeros(NM + 1)
        aj = np.full(NM + 1, -1, np.int64)
        for p in range(1, NM + 1):
            if best[p] > fj[p - 1] and best[p] > f[j - 1][p]:
                fj[p], aj[p] = best[p], bl[p]
            elif f[j - 1][p] >= fj[p - 1]:
                fj[p], aj[p] = f[j - 1][p], -2   # -2: fewer heroes
            else:
                fj[p], aj[p] = fj[p - 1], -1
        f[j], arg[j] = fj, aj
    out = []
    j, p = K, NM
    while j > 0 and p > 0:
        if arg[j][p] == -1:
            p -= 1
        elif arg[j][p] == -2:
            j -= 1
        else:
            L = int(arg[j][p])
            out.append((p - L, p))
            p = max(0, p - L - GAP)
            j -= 1
    return sorted(out), f[K][NM]


def block_tick(lo, hi, g):
    # a tick in (lo, hi] that starts a 2^g block of the keyframe tick counter, as close to the middle as possible
    best = None
    mid = (lo + hi) / 2.0
    for kf in range(max(0, (lo + 1) // TPK), hi // TPK + 1):
        base = kf * TPK
        for m in range(max(0, (lo + 1 - base) >> g), ((hi - base) >> g) + 1):
            t = base + (m << g)
            if lo < t <= hi and (t - base) < TPK:
                if best is None or abs(t - mid) < abs(best - mid):
                    best = t
    if best is None:
        raise ValueError('no %d-tick block start in (%d, %d]' % (1 << g, lo, hi))
    return best, min(best - lo - 1, hi - best)


def switch_ticks(heroes, g):
    sw, margin = [], 10 ** 9
    for a, b in heroes:
        s, m1 = block_tick(int(latch_tick[a - 1]) if a > 0 else -1, int(latch_tick[a]), g)
        e, m2 = block_tick(int(latch_tick[b - 1]), int(latch_tick[b]), g)
        sw.append((s, e))
        margin = min(margin, m1, m2)
    return sw, margin


def apply(heroes, sw, R_reg, R_hero, mm0):
    # exact on-screen model: hero h shows when S_h <= latch tick < E_h
    lt = latch_tick[:NM]
    ids = np.minimum(NKF - 1, lt // TPK)
    mm = mm0.copy()
    hid = np.full(NM, -1)
    for h, (s, e) in enumerate(sw):
        on = (lt >= s) & (lt < e)
        hid[on] = h
    for h in range(len(sw)):
        ks = np.nonzero(hid == h)[0]
        if len(ks):
            mm[ks] = np.bitwise_count(R_hero[h][None, :] ^ SM[ks]).sum(axis=1)
    for h, (a, b) in enumerate(heroes):
        assert (hid[a:b] == h).all() and (b >= NM or hid[b] != h) and (a == 0 or hid[a - 1] != h), 'switch ticks miss the window'
    return mm, ids, hid


NONE_BLK = 127
KEEP_REGULAR = 8


def perkf_select(gain, K, lmax, mm0):
    # one hero window per regular keyframe interval, inside it; top K keyframes by gain
    ids0 = np.minimum(NKF - 1, latch_tick[:NM] // TPK)
    best = []
    for k in range(NKF):
        ks = np.nonzero(ids0 == k)[0]
        if not len(ks):
            continue
        k0, k1 = int(ks[0]), int(ks[-1]) + 1
        bg, bw = 0.0, None
        for a in range(k0, k1):
            # the regular keyframe stays on screen for at least KEEP_REGULAR moments of its interval
            for L in range(1, min(lmax, k1 - a, (k1 - k0) - KEEP_REGULAR) + 1):
                if gain[a, L - 1] > bg:
                    bg, bw = gain[a, L - 1], (a, a + L)
        if bw is not None:
            best.append((bg, k, bw))
    best.sort(reverse=True)
    pick = sorted(best[:K], key=lambda x: x[1])
    return [(k, w) for _, k, w in pick]


def perkf_blocks(k, a, b, g=8):
    # start/end 2^g-tick blocks of kf_tick inside keyframe k; NONE_BLK when the hero runs to the boundary
    base = k * TPK
    lo = int(latch_tick[a - 1]) if a > 0 else -1
    hi = int(latch_tick[a])
    cands = [m for m in range(0, (TPK - 1 >> g) + 1) if lo < base + (m << g) <= hi]
    if not cands:
        raise ValueError('no start block for hero in kf %d' % k)
    mid = (lo + hi) / 2.0
    sb = min(cands, key=lambda m: abs(base + (m << g) - mid))
    s_tick = base + (sb << g)
    margin = min(s_tick - lo - 1, hi - s_tick)
    if b < NM and int(latch_tick[b]) >= base + TPK and int(latch_tick[b - 1]) < base + TPK:
        eb, e_tick = NONE_BLK, base + TPK
        margin = min(margin, e_tick - int(latch_tick[b - 1]) - 1, int(latch_tick[b]) - e_tick)
    else:
        lo, hi = int(latch_tick[b - 1]), int(latch_tick[b])
        cands = [m for m in range(0, (TPK - 1 >> g) + 1) if lo < base + (m << g) <= hi]
        if not cands:
            raise ValueError('no end block for hero in kf %d' % k)
        mid = (lo + hi) / 2.0
        eb = min(cands, key=lambda m: abs(base + (m << g) - mid))
        e_tick = base + (eb << g)
        margin = min(margin, e_tick - lo - 1, hi - e_tick)
    return sb, eb, s_tick, e_tick, margin


def main_perkf(a, gain, mm0, st0, R_reg):
    results = {}
    for K in a.K:
        sel = perkf_select(gain, K, a.lmax, mm0)
        heroes = [w for _, w in sel]
        slots, sw, margin = [], [], 10 ** 9
        for k, (x, y) in sel:
            sb, eb, s_t, e_t, m = perkf_blocks(k, x, y)
            slots.append([int(k), int(sb), int(eb)])
            sw.append((s_t, e_t))
            margin = min(margin, m)
        f0 = np.array([sidx[x] for x, _ in heroes])
        f1 = np.array([sidx[y - 1] + 1 for _, y in heroes])
        hg = consensus(f0, f1)
        R_hero = pack(render80(hg))
        mm, ids, hid = apply(heroes, sw, R_reg, R_hero, mm0)
        st = stats(mm)
        lens = sorted(y - x for x, y in heroes)
        print('K %d perkf %s: %s | lengths %s | switch margin %d ticks' % (K, a.penalty, st, lens, margin), flush=True)
        results[K] = dict(K=K, mode='perkf', penalty=a.penalty, lmin=a.lmin, lmax=a.lmax, stats=st, base=st0,
                          heroes=[[int(x), int(y)] for x, y in heroes], kf_slots=slots,
                          switch_ticks=[[int(s), int(e)] for s, e in sw], g_bits=8, margin_ticks=int(margin),
                          source_frames=[[int(x), int(y)] for x, y in zip(f0, f1)],
                          coarse_rows=[g_to_rows(g) for g in hg], per_moment_mismatches=[int(v) for v in mm])
        if a.out:
            out = a.out if len(a.K) == 1 else a.out.replace('.json', '_K%d.json' % K)
            json.dump(results[K], open(out, 'w'), indent=1)
    return results


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('K', type=int, nargs='+')
    p.add_argument('--penalty', default='steps', choices=sorted(PENALTIES))
    p.add_argument('--lmin', type=int, default=3)
    p.add_argument('--lmax', type=int, default=50)
    p.add_argument('--out', default='')
    p.add_argument('--mode', choices=['perkf', 'free'], default='perkf',
                   help='perkf: at most one hero inside each regular keyframe interval (the RTL); free: any windows')
    a = p.parse_args(argv)
    t0 = time.time()
    pa, reg = regular()
    R_reg = pack(render80(reg))
    ids0 = np.minimum(NKF - 1, latch_tick[:NM] // TPK)
    mm0 = mismatches(R_reg, ids0)
    st0 = stats(mm0)
    print('base main-ls64', st0, flush=True)
    mmt = table(a.lmax)
    gain = gains_for(mmt, mm0, PENALTIES[a.penalty], a.lmin, a.lmax)
    print('gains ready %.1fs' % (time.time() - t0), flush=True)
    if a.mode == 'perkf':
        return main_perkf(a, gain, mm0, st0, R_reg)
    results = {}
    for K in a.K:
        heroes, val = dp(gain, K, a.lmax)
        for g in G_CHOICES:
            try:
                sw, margin = switch_ticks(heroes, g)
            except ValueError:
                continue
            if margin >= MIN_MARGIN:
                break
        f0 = np.array([sidx[x] for x, _ in heroes])
        f1 = np.array([sidx[y - 1] + 1 for _, y in heroes])
        hg = consensus(f0, f1)
        R_hero = pack(render80(hg))
        mm, ids, hid = apply(heroes, sw, R_reg, R_hero, mm0)
        st = stats(mm)
        lens = [y - x for x, y in heroes]
        print('K %d %s: %s | lengths %s | grid %d ticks, switch margin %d ticks' % (
            K, a.penalty, st, sorted(lens), 1 << g, margin), flush=True)
        results[K] = dict(K=K, penalty=a.penalty, lmin=a.lmin, lmax=a.lmax, stats=st, base=st0,
                          heroes=[[int(x), int(y)] for x, y in heroes],
                          switch_ticks=[[int(s), int(e)] for s, e in sw], g_bits=g, margin_ticks=int(margin),
                          source_frames=[[int(x), int(y)] for x, y in zip(f0, f1)],
                          coarse_rows=[g_to_rows(g) for g in hg])
        if a.out:
            out = a.out if len(a.K) == 1 else a.out.replace('.json', '_K%d.json' % K)
            json.dump(results[K], open(out, 'w'), indent=1)
    return results


if __name__ == '__main__':
    main()
