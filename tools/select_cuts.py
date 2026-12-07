#!/usr/bin/env python3
# Cut-timed keyframe selection for the Strategy 5 ROM (needs numpy).
# Segment [a, b) of 1/30 s moments shows the window consensus of source frames sidx[a] .. sidx[b-1], computed
# exactly like gen_video_rom.py's consensus mode (5x5 box downsample to 16x12, per-pixel majority, ties white),
# displayed through Scale2x and scored at 80x60 against the source frame of every moment.
# Chooses N segment boundaries that maximise the worst moment accuracy, then the mean.
# usage: python3 tools/select_cuts.py N [--out tools/video_schedule.json]
#        python3 tools/gen_video_rom.py --moments p400 --schedule tools/video_schedule.json
import json, os, sys, time
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_BIN = os.path.join(ROOT, '.scratch', 'exp', 'fetched', 'badapple80x60.bin')
OUT = os.path.join(ROOT, '.scratch', 'cuts')
os.makedirs(OUT, exist_ok=True)
NS, NM, SONG_S = 6562, 6572, 219.07
LMAX = 1024
CUT = 2400   # prune once every segment in a chunk dips below 50% somewhere
t0 = time.time()

raw = np.fromfile(SRC_BIN, np.uint8)
src = np.unpackbits(raw.reshape(NS, 600), axis=1).reshape(NS, 60, 80).astype(np.uint8)
sidx = np.array([min(NS - 1, int(k / 30 * NS / SONG_S)) for k in range(NM)])

# 16x12 downsample of every source frame (5x5 boxes)
cnt = src.reshape(NS, 12, 5, 16, 5).sum(axis=(2, 4))
d16 = (cnt * 2 >= 25).astype(np.int32).reshape(NS, 192)
csum = np.zeros((NS + 1, 192), np.int32)
csum[1:] = np.cumsum(d16, axis=0)

# Scale2x index maps (exact gen_video_rom.scale2x_frame_int)
yy, xx = np.meshgrid(np.arange(24), np.arange(32), indexing='ij')
ly, lx = yy >> 1, xx >> 1
ny = np.where(yy & 1, np.minimum(ly + 1, 11), np.maximum(ly - 1, 0))
nx = np.where(xx & 1, np.minimum(lx + 1, 15), np.maximum(lx - 1, 0))
I_C, I_H, I_V, I_D = ly * 16 + lx, ly * 16 + nx, ny * 16 + lx, ny * 16 + nx


def ov(nb, bsz, nc, csz):
    a = np.zeros((nb, nc), np.int32)
    for b in range(nb):
        for c in range(nc):
            a[b, c] = max(0, min(b * bsz + bsz, c * csz + csz) - max(b * bsz, c * csz))
    return a


AY, AX = ov(60, 8, 24, 20), ov(80, 8, 32, 20)
AYF, AXF = AY.astype(np.float32), AX.astype(np.float32)


def render80(g):
    # g: (U, 192) 0/1 -> (U, 60, 80) bool, picture on VGA mapped to 80x60 (>= 32 of 64 white)
    c, h, v, d = g[:, I_C], g[:, I_H], g[:, I_V], g[:, I_D]
    px = np.where((h == v) & (h == d), h, c).astype(np.float32).reshape(-1, 24, 32)
    counts = np.matmul(np.matmul(AYF, px), AXF.T)
    return counts >= 31.5


def pack(b):
    return np.ascontiguousarray(np.packbits(b.reshape(b.shape[0], -1), axis=1)).view(np.uint64)


SP = pack(src.astype(bool))          # (NS, 75)
SM = SP[sidx]                         # (NM, 75)


def consensus(f0, f1):
    n = (f1 - f0)[:, None]
    return ((csum[f1] - csum[f0]) * 2 >= n).astype(np.int32)


def build_tables():
    path = os.path.join(OUT, 'tables_%d.npz' % LMAX)
    if os.path.exists(path):
        z = np.load(path)
        return z['mx'], z['sm']
    mx = np.full((NM, LMAX), 4801, np.int16)   # max mismatches over segment [a, a+l+1)
    sm = np.zeros((NM, LMAX), np.int32)        # total mismatches
    CH = 32
    for a in range(NM):
        Lall = min(LMAX, NM - a)
        for c0 in range(0, Lall, CH):
            L = min(Lall, c0 + CH)
            bs = np.arange(a + 1 + c0, a + L + 1)
            f0 = np.full(len(bs), sidx[a])
            f1 = sidx[bs - 1] + 1
            g = consensus(f0, f1)
            keys, inv = np.unique(np.packbits(g.astype(np.uint8), axis=1), axis=0, return_inverse=True)
            inv = inv.reshape(-1)
            gu = np.unpackbits(keys, axis=1)[:, :192].astype(np.int32)
            R = pack(render80(gu))
            mm = np.bitwise_count(R[:, None, :] ^ SM[None, a:a + L, :]).sum(axis=2).astype(np.int32)
            cmx = np.maximum.accumulate(mm, axis=1)
            csm = np.cumsum(mm, axis=1)
            li = np.arange(c0, L)
            mx[a, c0:L] = cmx[inv, li]
            sm[a, c0:L] = csm[inv, li]
            if mx[a, c0:L].min() > CUT:
                break
        if a % 250 == 0:
            print('tables a %d %.1fs' % (a, time.time() - t0), flush=True)
    np.savez(path, mx=mx, sm=sm)
    return mx, sm


mx, sm = build_tables()
print('tables ready %.1fs' % (time.time() - t0), flush=True)


def min_segments(m):
    # fewest segments covering [0, NM) with every segment's max mismatches <= m
    best = np.full(NM + 1, 10 ** 6, np.int32)
    best[0] = 0
    feas = mx <= m
    for b in range(1, NM + 1):
        L = min(LMAX, b)
        a = np.arange(b - L, b)
        ok = feas[a, b - 1 - a]
        if ok.any():
            best[b] = best[a[ok]].min() + 1
    return int(best[NM])


def best_floor(N):
    lo, hi = 0, 4800    # smallest m with min_segments(m) <= N
    while lo < hi:
        mid = (lo + hi) // 2
        if min_segments(mid) <= N:
            hi = mid
        else:
            lo = mid + 1
    return lo


def min_total(N, m):
    # exactly N segments, all with max mismatches <= m, minimise total mismatches
    INF = 1 << 40
    S = np.where(mx <= m, sm.astype(np.int64), INF)
    prev = np.full(NM + 1, INF, np.int64)
    prev[0] = 0
    choice = np.zeros((N, NM + 1), np.int16)
    for n in range(N):
        new = np.full(NM + 1, INF, np.int64)
        arg = np.zeros(NM + 1, np.int16)
        for l in range(LMAX):
            vals = prev[:NM - l] + S[:NM - l, l]
            tgt = new[l + 1:]
            better = vals < tgt
            if better.any():
                tgt[better] = vals[better]
                arg[l + 1:][better] = l
        prev = np.minimum(new, INF)
        choice[n] = arg
    assert prev[NM] < INF, 'infeasible'
    bounds = [NM]
    b = NM
    for n in range(N - 1, -1, -1):
        l = int(choice[n, b])
        b = b - l - 1
        bounds.append(b)
    assert b == 0
    return int(prev[NM]), bounds[::-1]


def frames_for(bounds):
    st = np.array(bounds[:-1])
    en = np.array(bounds[1:])
    g = consensus(sidx[st], sidx[en - 1] + 1)
    return g


mx, sm = mx[:, :512].copy(), sm[:, :512].copy()
LMAX = 512
out_path = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
for N in [int(x) for x in sys.argv[1:] if x.isdigit()]:
    m = best_floor(N)
    tot, bounds = min_total(N, m)
    g = frames_for(bounds)
    R = render80(g)
    seg_of = np.repeat(np.arange(N), np.diff(bounds))
    acc = (R[seg_of] == src[sidx].astype(bool)).sum(axis=(1, 2)) / 48
    s = np.sort(acc)
    stt = dict(mean=float(acc.mean()), p10=float(s[NM // 10]), worst=float(s[0]), below75=int((acc < 75).sum()))
    rows = [[int(sum(int(g[n, y * 16 + x]) << x for x in range(16))) for y in range(12)] for n in range(N)]
    durs = [int(x) for x in np.diff(bounds)]
    json.dump(dict(N=N, floor_mismatch=m, boundaries=[int(b) for b in bounds], durations_moments=durs,
                   coarse_rows=rows, source_frames=NS, stats=stt), open(out_path or os.path.join(OUT, 'cut%d.json' % N), 'w'))
    print('N %d floor %.2f%% | schedule model: mean %.2f p10 %.2f worst %.2f below75 %d | max dur %d  %.1fs' % (
        N, (4800 - m) / 48, stt['mean'], stt['p10'], stt['worst'], stt['below75'], max(durs), time.time() - t0), flush=True)
