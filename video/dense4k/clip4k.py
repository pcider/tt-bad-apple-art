#!/usr/bin/env python3
# v3 "dense" 4K clip: Metal4 and silicon panels of each frames own chip, source and chip VGA insets, that chips
# routing-error curve, per-chip numbers, running totals and a timeline of routing time over all frames. Video only.
# usage: clip4k.py --frames A B --out x.mp4 | --still F out.png
import argparse, csv, json, math, os, subprocess, sys
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
N = os.path.expanduser("~/sv2-node"); RES = N + "/farm/res/"; SRC = N + "/v1/src/bad_apple.mp4"; CHIP = N + "/v1/v2/sim175/out/chip_vga.mkv"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE + "/../gh/video"); from make_clip_v3 import reader
W, H = 3840, 2160; PW, PH = 1700, 1596; X1, X2, Y0 = 160, 1980, 128; XR = X2 + PW; cv2.setNumThreads(1)
T = "/usr/share/fonts/TTF/DejaVuSans"; ft = lambda n, z: ImageFont.truetype(T + n + ".ttf", z)
BG, INK, SEC, MUT, GRID, AMB, DIM = (12, 12, 15), (242, 242, 246), (190, 190, 200), (128, 128, 140), (46, 46, 54), (232, 178, 88), (74, 70, 64)
S = json.load(open(HERE + "/stats.json")); NF = len(S)
fT, fF, fN, fL, fV, fC, fS = ft("-Bold", 52), ft("Mono-Bold", 56), ft("-Bold", 66), ft("", 28), ft("", 29), ft("-Bold", 31), ft("", 24)
CX, CY, CW, CH = X1 + 720, 1790, 640, 214                       # error curve
TX, TY, TW_, TH_ = X1, 2064, XR - X1, 66                        # timeline
YR = 1764

def num(v): return "{:,}".format(int(round(v)))
def curve(s):
    v = list(s["traj"]); e = s["j"]["route"]; eco = 0
    if v[-1]: v.append(0); eco = 1
    return [(CX + CW * i / 41, CY + CH - CH * math.log10(1 + y) / math.log10(6001)) for i, y in enumerate(v)], eco

def timeline():
    t = np.array([float(s["j"]["t_route_all_tries"]) / 60 for s in S]); top = t.max(); x = np.floor(np.arange(NF) * TW_ / NF).astype(int)
    c = np.zeros(TW_); n = np.zeros(TW_); np.add.at(c, x, t); np.add.at(n, x, 1); idx = np.arange(TW_); c = np.interp(idx, idx[n > 0], c[n > 0] / n[n > 0])
    h = np.clip(c / 60 * TH_, 2, TH_); m = (TH_ - np.arange(TH_))[:, None] <= h[None, :]; return m, c.max()
TM, TMAX = timeline()
TB = np.zeros((TH_, TW_, 3), np.uint8); TB[:] = BG; TB[TM] = DIM; TA = np.zeros((TH_, TW_, 3), np.uint8); TA[:] = BG; TA[TM] = AMB

def base():
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    d.text((X1, 34), "Bad Apple!! but every frame is a working chip", font=fT, fill=INK)
    for v in (1, 10, 100, 1000):
        y = CY + CH - CH * math.log10(1 + v) / math.log10(6001); d.line([CX, y, CX + CW, y], fill=GRID, width=2); d.text((CX - 14, y), num(v), font=fS, fill=MUT, anchor="rm")
    d.line([CX, CY + CH, CX + CW, CY + CH], fill=MUT, width=2); d.text((CX + CW, YR - 4), "routing errors left, per pass", font=fS, fill=SEC, anchor="ra")
    d.text((TX, TY - 8), "routing time per chip", font=fS, fill=SEC, anchor="lb"); d.text((TX + TW_, TY - 8), "all 6,572 frames, bars capped at 60 min", font=fS, fill=MUT, anchor="rb")
    return im
BASE = base()

def frame(f, sv, cv_, cache):
    s = S[f]; j = s["j"]; k = s["key"]
    if k not in cache:
        cache.clear(); m = cv2.imread(HERE + "/fast/%05d.png" % s["shown"]); d_ = cv2.imread(RES + k + "/delayered.png")
        cache[k] = (m[..., ::-1], cv2.resize(d_, (PW, PH), interpolation=cv2.INTER_AREA)[..., ::-1])
    a = np.array(BASE); a[Y0:Y0 + PH, X1:X1 + PW], a[Y0:Y0 + PH, X2:X2 + PW] = cache[k]
    a[YR:YR + 240, X1:X1 + 320] = sv; a[YR:YR + 240, X1 + 336:X1 + 336 + 320 - 56] = cv_[:, 28:292]
    px = int(TW_ * (f + 1) / NF); a[TY:TY + TH_, TX:TX + TW_] = TB; a[TY:TY + TH_, TX:TX + px] = TA[:, :px]
    im = Image.fromarray(a); d = ImageDraw.Draw(im, "RGBA")
    d.text((XR, 32), "FRAME %04d" % f, font=fF, fill=INK, anchor="ra")
    for x, lab in ((X1, "METAL4 WIRING"), (X2, "SILICON, METAL STRIPPED")):
        w = d.textlength(lab, font=fC); d.rectangle([x, Y0 + PH - 54, x + w + 36, Y0 + PH], fill=(0, 0, 0, 190)); d.text((x + 18, Y0 + PH - 45), lab, font=fC, fill=INK)
    for x, w, lab in ((X1, 320, "SOURCE"), (X1 + 336, 264, "CHIP VGA OUT")):
        d.rectangle([x - 1, YR - 1, x + w, YR + 240], outline=(110, 110, 120, 255), width=2); d.rectangle([x, YR + 208, x + w, YR + 240], fill=(0, 0, 0, 190)); d.text((x + 8, YR + 210), lab, font=fS, fill=INK)
    d.rectangle([TX + px - 2, TY - 6, TX + px + 2, TY + TH_], fill=INK)
    for b in range(5, 0, -1):                                    # the curves of the previous chips fade out behind this one
        if f - b >= 0 and S[f - b]["key"] != k: d.line(curve(S[f - b])[0], fill=AMB + (18 * (6 - b),), width=3)
    p, eco = curve(s); d.line(p, fill=AMB + (255,), width=6, joint="curve"); x, y = p[-1]; d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=INK)
    d.text((x + 20, y - 16) if x < CX + CW - 110 else (x + 6, y - 74), "0 left", font=fS, fill=INK, anchor="lm" if x < CX + CW - 110 else "rm")
    t = s["tot"]; X = CX + CW + 80
    for i, (v, lab) in enumerate(((t["chips"], "chips built"), (t["nets"], "wires rerouted"), (t["viol"], "routing errors cleared"), (t["minutes"] / 60, "compute hours"))):
        xx = X + (i % 2) * 500; yy = YR - 8 + (i // 2) * 126; d.text((xx, yy), num(v), font=fN, fill=INK); d.text((xx + 4, yy + 84), lab, font=fL, fill=SEC)
    mv = s["moved"]; eco_n = j["route"].split(",")[1].strip().split()[0]; mean = s["move_sum"] / mv if mv else 0
    cols = ((("placed in", "%d s" % j["t_place"]), ("routed in", "%.1f min" % (float(j["t_route_all_tries"]) / 60)), ("router passes", j["drt_iters"]), ("repair rounds", eco_n), ("signed off in", "%.1f min" % ((j["t_finish"] + j["t_picture"] + j["t_signoff_renders"]) / 60)), ("picture pull", "λ %g" % j["lambda"])),
            (("cells moved", num(mv)), ("mean move", "%.1f µm" % mean), ("nets rerouted", num(j["rerouted"])), ("Metal4 wire", "%.1f mm" % (j["m4_wl_um"] / 1000)), ("Metal4 art", "%s µm²" % num(j["art_um2"])), ("density rules", "%d low" % len(j["klayout"]))),
            (("Magic DRC", j["magic_drc"]), ("LVS", "match" if j["lvs"] else "FAIL"), ("connectivity", j["conn"].lower()), ("antenna", len(j["antenna"])), ("setup, typical", "%+.1f ns" % j["m4_tt_setup"]), ("setup, slow", "%+.1f ns" % j["m4_ss_setup"])))
    x = X + 960; cw = (XR - x + 40) / 3
    for c, col in enumerate(cols):
        for i, (lab, v) in enumerate(col):
            yy = YR + 1 + i * 41; xx = x + c * cw; d.text((xx, yy), lab, font=fV, fill=MUT); d.text((xx + cw - 40, yy), str(v), font=fV, fill=INK, anchor="ra")
    return np.asarray(im, np.uint8)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--frames", nargs=2, type=int); ap.add_argument("--out"); ap.add_argument("--still", nargs=2); a = ap.parse_args()
    f0, f1 = (int(a.still[0]),) * 2 if a.still else a.frames; cache = {}; src = reader(SRC, max(0, (f0 - 0.5) / 30), 320, 240)   # half a frame early: the exact time can round up to the next frame
    chip = reader(CHIP, f0 * 1001 / 30000, 320, 240, "30000/1001")   # exact time is right for this file (checked at every segment start)
    if a.still: Image.fromarray(frame(f0, next(src), next(chip), cache)).save(a.still[1]); sys.exit()
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-framerate", "30", "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-threads", "3", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    for f in range(f0, f1 + 1): enc.stdin.write(frame(f, next(src), next(chip), cache).tobytes())
    enc.stdin.close(); sys.exit(enc.wait())
