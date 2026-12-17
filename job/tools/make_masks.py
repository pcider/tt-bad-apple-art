#!/usr/bin/env python3
# thresholded picture of every video frame (one pass, hysteresis carried through) -> farm/masks/cNNN.npz (30 frames each,
# packed bits) and farm/masks/index.csv (frame, rep = first frame of the run of identical pictures, black fraction)
import csv, hashlib, os, subprocess, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(H)); os.environ['SV_CANVAS'] = 'k175'
import gen_frames_v2 as G  # noqa
O = os.path.join(H, 'masks'); os.makedirs(O, exist_ok=True)
p = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-i', G.VIDEO, '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE)
m = None; last = None; rep = 0; i = 0; buf = {}; rows = []
while True:
    b = p.stdout.read(480 * 360); end = len(b) < 480 * 360
    if buf and (end or i % 30 == 0): np.savez_compressed(os.path.join(O, 'c%03d.npz' % ((i - 1) // 30)), **buf); buf = {}
    if end: break
    m = G.picture(np.frombuffer(b, np.uint8).reshape(360, 480), m); k = np.packbits(m); h = hashlib.blake2b(k.tobytes(), digest_size=16).digest()
    if h != last: rep, last = i, h
    buf['f%05d' % i] = k; rows.append((i, rep, round(1 - m.mean(), 4))); i += 1
with open(os.path.join(O, 'index.csv'), 'w', newline='') as fh: w = csv.writer(fh); w.writerow(('frame', 'rep', 'black')); w.writerows(rows)
print('MASKS_DONE', i, 'frames', len({r[1] for r in rows}), 'distinct')
