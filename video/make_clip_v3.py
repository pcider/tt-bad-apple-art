#!/usr/bin/env python3
# v3 1080p clip: both panels are renders of the same per-frame chip from the batch runs (Metal4 view and delayered
# silicon), source PV and simulated chip VGA insets, frame number and that chip's routing and sign-off. Video only;
# the audio is muxed once on the full video.
# usage: make_clip_v3.py --frames A B --chips chips.csv --out x.mp4 | --still F out.png
# env: SV_RES (unpacked results: <archive>/<fdir>/{metal,delayered}.png), SV_SRC, SV_CHIP, SV_FONTS
import argparse, csv, os, subprocess
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
RES = os.environ.get('SV_RES', 'res'); SRC = os.environ.get('SV_SRC', 'bad_apple.mp4'); CHIP = os.environ.get('SV_CHIP', 'chip_vga.mkv')
F = os.environ.get('SV_FONTS', '/usr/share/fonts/truetype/dejavu/'); FPS = 30; W, H = 1920, 1080; PW, PH = 850, 798


def reader(path, start, w, h, fps='30'):
    p = subprocess.Popen(['ffmpeg', '-loglevel', 'quiet', '-ss', '%.4f' % start, '-i', path, '-vf', 'fps=%s,scale=%d:%d:flags=neighbor' % (fps, w, h),
                          '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    last = np.zeros((h, w, 3), np.uint8)
    while True:
        b = p.stdout.read(w * h * 3)
        if len(b) == w * h * 3: last = np.frombuffer(b, np.uint8).reshape(h, w, 3)
        yield last


def panel(path):
    im = cv2.imread(path); return cv2.cvtColor(cv2.resize(im, (PW, PH), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--frames', nargs=2, type=int); ap.add_argument('--chips', required=True)
    ap.add_argument('--out', default=''); ap.add_argument('--still', nargs=2, default=None)
    ap.add_argument('--title', default='Bad Apple!! but every frame is a working chip  (v3)'); a = ap.parse_args()
    f0, f1 = (int(a.still[0]),) * 2 if a.still else a.frames
    rows = {int(r['frame']): r for r in csv.DictReader(open(a.chips))}
    ft = ImageFont.truetype(F + 'DejaVuSans-Bold.ttf', 30); fs = ImageFont.truetype(F + 'DejaVuSans.ttf', 17)
    fl = ImageFont.truetype(F + 'DejaVuSans-Bold.ttf', 18); fm = ImageFont.truetype(F + 'DejaVuSansMono.ttf', 16); fb = ImageFont.truetype(F + 'DejaVuSansMono.ttf', 30)
    iw, ih = 200, 150; src = reader(SRC, f0 / FPS, iw, ih); chip = reader(CHIP, f0 * 1001 / 30000, iw, ih, '30000/1001')
    enc = None if a.still else subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H),
        '-framerate', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-threads', os.environ.get('SV_X264_THREADS', '4'),
        '-pix_fmt', 'yuv420p', '-movflags', '+faststart', a.out], stdin=subprocess.PIPE)
    x1, x2, y0 = 80, W - 80 - PW, 92; cache = {}
    for f in range(f0, f1 + 1):
        r = rows[f]; d_ = os.path.join(RES, r['archive'], r['fdir'])
        if d_ not in cache:
            cache.clear(); cache[d_] = (panel(os.path.join(d_, 'metal.png')), panel(os.path.join(d_, 'delayered.png')))
        m, s = cache[d_]
        img = Image.new('RGB', (W, H), (12, 12, 15)); img.paste(Image.fromarray(m), (x1, y0)); img.paste(Image.fromarray(s), (x2, y0))
        d = ImageDraw.Draw(img, 'RGBA')
        d.text((x1, 16), a.title, font=ft, fill=(240, 240, 244, 255))
        d.text((x1, 56), 'GF180MCU Tiny Tapeout 1x2 tile, 346.64 x 325.36 um. Each frame is its own placed, routed and signed-off layout; both views show that layout.', font=fs, fill=(185, 185, 195, 255))
        t = 'FRAME %04d' % f; d.text((W - 52 - d.textlength(t, font=fb), 14), t, font=fb, fill=(255, 255, 255, 255))
        for x, lab in ((x1, 'METAL4: signal wires rerouted to follow the picture, picture drawn in Metal4'),
                       (x2, 'SILICON (delayered): logic cells placed to follow the picture')):
            d.rectangle([x, y0 + PH - 30, x + PW, y0 + PH], fill=(0, 0, 0, 170)); d.text((x + 10, y0 + PH - 26), lab, font=fl, fill=(235, 235, 240, 255))
        yb = y0 + PH + 12; sv = next(src); cv_ = next(chip)
        for xi, pic, lab in ((x1, sv, 'SOURCE'), (x1 + iw + 14, cv_, 'CHIP VGA (sim)')):
            img.paste(Image.fromarray(pic), (xi, yb)); d.rectangle([xi - 1, yb - 1, xi + iw, yb + ih], outline=(150, 150, 160, 255), width=1)
            d.rectangle([xi, yb + ih - 20, xi + iw, yb + ih], fill=(0, 0, 0, 170)); d.text((xi + 5, yb + ih - 19), lab, font=fs, fill=(230, 230, 235, 255))
        sh = int(r['shown']); own = r['chip_frame'] != '' and int(r['chip_frame']) == f
        whose = 'this frame' if own else ('repeats the chip of frame %d' % sh if r['chip_frame'] != '' else 'no clean chip for this frame: showing the chip of frame %d' % sh)
        rt = r['route'].split(',')[0]; eco = r['route'].split(',')[1].strip() if ',' in r['route'] else ''
        lines = ['t = %6.2f s   chip: %s' % (f / FPS, whose),
                 'placed and routed in %.1f min (%s, %s, %s start), Metal4: %s nets rerouted, %s fallback' % (float(r['t_route'] or 0) / 60, rt, eco, r['start'], r['rerouted'], r['fallback']),
                 'sign-off: Magic DRC %s, LVS %s, connectivity %s, antenna %s' % (r['magic'], 'match' if r['lvs'] == 'True' else 'FAIL', r['conn'], r['antenna']),
                 'timing (tt): setup %+.2f ns' % float(r['tt_setup'] or 0)]
        xt = x1 + 2 * iw + 40
        for i, ln in enumerate(lines): d.text((xt, yb + 8 + i * 28), ln, font=fm, fill=(210, 222, 210, 255))
        arr = np.asarray(img, np.uint8)
        if a.still: cv2.imwrite(a.still[1], cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)); print('STILL', a.still[1]); return
        enc.stdin.write(arr.tobytes())
    enc.stdin.close(); enc.wait(); print('CLIP_DONE', a.out)


if __name__ == '__main__': main()
