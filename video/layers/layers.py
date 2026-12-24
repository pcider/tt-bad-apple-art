#!/usr/bin/env python3
# 1080p "every layer" clip: each mask layer of every chip in its own panel, all layers stacked on the left.
# Drawn straight from the signed-off GDS of each chip; brightness per layer is fixed for the whole video.
# usage: layers.py --frames A B --out x.mp4 | --still F out.png
import argparse, csv, os, subprocess, sys
N = os.path.expanduser("~/sv2-node"); os.environ["SV_CANVAS"] = "k175"; os.environ.setdefault("SV_BUILDS", N + "/v1/v2/job_bundle/builds")
sys.path[:0] = [N + "/v1/v2/render", N + "/v3/gh/video"]
import numpy as np, cv2
import klayout.db as db
from PIL import Image, ImageDraw, ImageFont
import render_v2 as RV
from make_clip_v3 import reader
R1 = RV.R1; cv2.setNumThreads(1)
W = 1344; H = int(round(W * RV.TH / RV.TW)); R1.W = W
CW, CH = 336, 315; SW = 490; SH = int(round(SW * RV.TH / RV.TW)); GX, GY, GAP = 532, 92, 10
LAY = [("WELLS + IMPLANTS", [(21, 0), (31, 0), (32, 0)], (122, 104, 168)), ("ACTIVE SILICON", [(22, 0)], (104, 178, 112)), ("POLYSILICON", [(30, 0)], (214, 92, 84)),
       ("CONTACTS", [(33, 0)], (226, 222, 212)), ("METAL1", [(34, 0)], (92, 142, 214)), ("VIA1", [(35, 0)], (206, 214, 228)), ("METAL2", [(36, 0)], (196, 112, 182)),
       ("VIA2", [(38, 0)], (228, 206, 224)), ("METAL3", [(42, 0)], (84, 186, 190)), ("VIA3", [(40, 0)], (206, 230, 226)), ("METAL4", [(46, 0)], (232, 178, 88))]
ALPHA = [.35, .8, .85, .9, .5, .9, .45, .9, .45, .9, .55]
R = {int(r["frame"]): r for r in csv.DictReader(open("../chips_final.csv"))}
FT = lambda n, s: ImageFont.truetype("/usr/share/fonts/noto/NotoSans-%s.ttf" % n, s)
fT, fL, fN, fS = FT("SemiBold", 34), FT("SemiBold", 17), FT("Medium", 21), FT("Regular", 17)
BG = np.array([17, 17, 20], np.float32)

def masks(f):
    r = R[f]; ly = db.Layout(); ly.read("../../farm/res/%s/%s/final.gds.gz" % (r["archive"], r["fdir"])); top = ly.cell("tt_um_pcider_bad_apple_vga"); bb = db.Box(0, 0, RV.TW, RV.TH); out, cnt = [], []
    for i, (_, ls, _) in enumerate(LAY):
        m, c = 0, 0
        for j, (l, d) in enumerate(ls):
            g = db.Region(top.begin_shapes_rec(ly.find_layer(l, d))); c += g.count(); a = R1.region_mask(g, bb, H).astype(np.float32); m = m + a * (1 if len(ls) == 1 else (.34, .66, .28)[j])
        out.append(m); cnt.append(c)
    return out, cnt
small = lambda m, w, h: cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)

def gains():
    p = "gains.npy"
    if not os.path.exists(p):
        s = [masks(f)[0] for f in (244, 1687, 3890, 5296)]
        np.save(p, [1 / max(.02, np.mean([np.percentile(small(q[i], CW, CH), 97) for q in s])) for i in range(len(LAY))])
    return np.load(p)

def chip(f, G):
    ms, cnt = masks(f); im = np.empty((1080, 1920, 3), np.float32); im[:] = BG
    for i, (m, (_, _, c)) in enumerate(zip(ms, LAY)):
        x, y = GX + (i % 4) * (CW + GAP), GY + (i // 4) * (CH + GAP); t = np.clip(small(m, CW, CH) * G[i], 0, 1)[..., None] ** .85
        im[y:y + CH, x:x + CW] = np.array([24, 24, 29]) * (1 - t) + np.array(c, np.float32) * t
    s = np.empty((SH, SW, 3), np.float32); s[:] = (24, 24, 29)
    for m, (_, _, c), a in zip(ms, LAY, ALPHA):
        t = (np.clip(small(m, SW, SH), 0, 1) * a)[..., None]; s = s * (1 - t) + np.array(c, np.float32) * t
    im[GY:GY + SH, 24:24 + SW] = np.clip((s - 60) * 1.25 + 60, 0, 255)
    return np.clip(im, 0, 255).astype(np.uint8), cnt

def tag(d, x, y, t):
    w = fL.getlength(t); d.rectangle((x, y, x + w + 14, y + 25), fill=(12, 12, 15)); d.text((x + 7, y + 1), t, font=fL, fill=(238, 236, 230))

def frame(f, src, cache, G):
    k = (R[f]["archive"], R[f]["fdir"])
    if cache.get("k") != k:
        a, cnt = chip(f, G); im = Image.fromarray(a); d = ImageDraw.Draw(im)
        for i, (n, _, c) in enumerate(LAY):
            tag(d, GX + (i % 4) * (CW + GAP), GY + (i // 4) * (CH + GAP) + CH - 25, n)
            y = 616 + i * 38; d.rectangle((24, y + 6, 44, y + 24), fill=c); d.text((58, y), n.replace("WELLS + IMPLANTS", "Wells + implants").capitalize() if i else "Wells + implants", font=fN, fill=(214, 211, 203))
            d.text((514, y), format(cnt[i], ","), font=fN, fill=(238, 236, 230), anchor="ra")
        tag(d, 24, GY + SH - 25, "ALL LAYERS STACKED"); d.text((24, 578), "Shapes drawn on each layer", font=fS, fill=(150, 148, 142))
        d.text((24, 1040), "Listed from the bottom layer up.", font=fS, fill=(150, 148, 142))
        d.text((24, 24), "Bad Apple!! but every frame is a working chip: every layer", font=fT, fill=(240, 238, 232))
        cache.update(k=k, im=im)
    im = cache["im"].copy(); d = ImageDraw.Draw(im); x, y = GX + 3 * (CW + GAP), GY + 2 * (CH + GAP)
    im.paste(Image.fromarray(src[..., :3]), (x, y)); tag(d, x, y + CH - 25, "SOURCE"); d.text((1906, 24), "FRAME %04d" % f, font=fT, fill=(240, 238, 232), anchor="ra")
    return np.asarray(im)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--frames", type=int, nargs=2); ap.add_argument("--still", nargs=2); ap.add_argument("--out"); a = ap.parse_args()
    f0, f1 = (int(a.still[0]),) * 2 if a.still else a.frames; G = gains(); cache = {}
    src = reader(N + "/v1/src/bad_apple.mp4", max(0, (f0 - 0.5) / 30), CW, CH)   # half a frame early, as in clip4k.py
    if a.still: Image.fromarray(frame(f0, next(src), cache, G)).save(a.still[1]); sys.exit()
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", "30", "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "2", a.out], stdin=subprocess.PIPE)
    for f in range(f0, f1 + 1): p.stdin.write(frame(f, next(src), cache, G).tobytes())
    p.stdin.close(); sys.exit(p.wait())
