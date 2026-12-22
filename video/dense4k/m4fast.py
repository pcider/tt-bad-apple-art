#!/usr/bin/env python3
# Metal4 view of farm chips at 4K panel size (1700 x 1596), straight from their signed-off GDS. Same material model as
# render_v2.py, but composed in memory at 2048 px with the film colours and noise (the same for every chip) kept
# between frames. Checked against the 4096 px path (metal4k.py).
# usage: m4fast.py <jobs> <out dir> <first> <last>      frames come from ../chips_final.csv; existing files are kept
import csv, os, sys, time
N = os.path.expanduser("~/sv2-node"); os.environ["SV_CANVAS"] = "k175"; os.environ.setdefault("SV_BUILDS", N + "/v1/v2/job_bundle/builds")
sys.path.insert(0, N + "/v1/v2/render")
import numpy as np, cv2
import klayout.db as db
from multiprocessing import Pool
import render_v2 as RV
R1, C1 = RV.R1, RV.C1; W = 2048; H = int(round(W * RV.TH / RV.TW)); F = {}

def init():
    cv2.setNumThreads(1); R1.W = W; h, w = int(round(4096 * RV.TH / RV.TW)), 4096
    dn = lambda a: cv2.resize(np.asarray(a, np.float32), (W, H), interpolation=cv2.INTER_AREA)
    var = 0.025 * C1.smooth_noise(h, w, 256, 1) + 0.008 * C1.smooth_noise(h, w, 32, 2); AL, SI = 1.2 + 7.0j, 4.0 + 0.05j
    for k, d, n, a in (("m3", .50, AL, .50), ("m2", .60, AL, .34), ("m1", 1.0, AL, .24), ("poly", 1.1, SI, .95), ("comp", .50, SI, .90), ("sub", 1.2, SI, .80)):
        F[k] = dn(C1.lut_film(d, n, var)) * np.float32(a)
    F["c4"] = dn(0.75 * np.array([0.93, 0.90, 0.84], np.float32) + 0.25 * C1.lut_film(0.80, AL, 0.3 * var)); F["grain"] = dn(C1.smooth_noise(h, w, 3, 3))

def render(gds):
    ly = db.Layout(); ly.read(gds); top = ly.cell("tt_um_pcider_bad_apple_vga"); bb = db.Box(0, 0, RV.TW, RV.TH); L = {}
    for n, (l, d) in (("comp", (22, 0)), ("poly", (30, 0)), ("m1", R1.STATIC["m1"]), ("m2", R1.STATIC["m2"]), ("m3", R1.STATIC["m3"]), ("m4", (46, 0))):
        L[n] = R1.region_mask(db.Region(top.begin_shapes_rec(ly.find_layer(l, d))), bb, H).astype(np.float32)
    m1, m2, m3, m4, poly, comp = (L[k] for k in ("m1", "m2", "m3", "m4", "poly", "comp")); g3, g2 = 1 - m3, 1 - m2; rest = g3 * g2 * (1 - m1); B = cv2.GaussianBlur
    U = F["m3"] * m3[..., None] + F["m2"] * (m2 * g3)[..., None] + F["m1"] * (m1 * g3 * g2)[..., None] + F["poly"] * (poly * rest)[..., None] \
        + F["comp"] * (comp * (1 - poly) * rest)[..., None] + F["sub"] * ((1 - poly) * (1 - comp) * rest)[..., None]
    lum = U.mean(-1, keepdims=True); U = B(np.clip(0.75 * (lum + 1.25 * (U - lum)), 0, 1), (0, 0), 0.45)
    hlow = 0.16 * B(m3, (0, 0), 2) + 0.10 * B(m2, (0, 0), 3) + 0.06 * B(m1, (0, 0), 3.5); gr = F["grain"]
    col = np.clip(F["c4"] * (m4 * (1 + 0.035 * gr * m4))[..., None] + U * (1 - m4)[..., None], 0, 1)
    hm = np.clip((B(m4, (0, 0), 0.8) + 0.25 * B(m4, (0, 0), 3) + hlow + 0.02 * gr * m4) / 1.6, 0, 1)
    S = RV.SH; n = RV.normals(B(hm, (0, 0), 0.5), S["bump"] * 0.5); l2 = np.array([-0.62, 0.42, 0.66], np.float32); l2 /= np.linalg.norm(l2)
    sh = S["coax"] * n[..., 2] ** S["pw"] + S["obl"] * np.clip(n @ l2, 0, 1) / l2[2]
    g = m4[..., None] * np.array(S["gm"], np.float32) + (1 - m4[..., None]) * np.array(S["gd"], np.float32)
    s = RV.neutral_dark(RV.lin_to_srgb(col * g * sh[..., None]))
    return cv2.resize((np.clip(s, 0, 1) * 255 + 0.5).astype(np.uint8)[..., ::-1], (1700, 1596), interpolation=cv2.INTER_AREA)

def job(a):
    gds, out = a; t = time.time(); im = render(gds); cv2.imwrite(out + ".tmp.png", im, [cv2.IMWRITE_PNG_COMPRESSION, 1]); os.replace(out + ".tmp.png", out); return time.time() - t

if __name__ == "__main__":
    j, out, a, b = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); os.makedirs(out, exist_ok=True); todo = {}
    for r in csv.DictReader(open("../chips_final.csv")):
        if a <= int(r["frame"]) <= b:
            o = "%s/%05d.png" % (out, int(r["shown"]))
            if not os.path.exists(o): todo[o] = "../../farm/res/%s/%s/final.gds.gz" % (r["archive"], r["fdir"])
    t0 = time.time()
    with Pool(j, init) as p: ts = list(p.imap_unordered(job, [(g, o) for o, g in todo.items()]))
    print("rendered", len(ts), "mean %.2f s each, wall %.0f s" % (sum(ts) / max(1, len(ts)), time.time() - t0))
