#!/usr/bin/env python3
# fixes applied to the bundle's working copy at job start (the bundle release asset stays as uploaded)
# 1. gen_frames_v2.raster: a box starting on the right or bottom tile edge was widened to x0 + 1 = w + 1 and indexed
#    past the prefix-sum array (IndexError, about 5% of frames). Clamping the start to the last pixel changes nothing
#    for frames that rendered before (any start on the edge crashed).
import os, sys
p = os.path.join(sys.argv[1], 'gen_frames_v2.py'); s = open(p).read()
for a, b in (('x0 = np.clip(np.round(a[:, 0] * sx).astype(int), 0, w);', 'x0 = np.clip(np.round(a[:, 0] * sx).astype(int), 0, w - 1);'),
             ('r0 = np.clip(np.round((TH - a[:, 3]) * sy).astype(int), 0, h);', 'r0 = np.clip(np.round((TH - a[:, 3]) * sy).astype(int), 0, h - 1);')):
    if b in s: continue
    assert s.count(a) == 1, 'fix_bundle: pattern not found: ' + a
    s = s.replace(a, b)
open(p, 'w').write(s); print('fix_bundle: raster clamp applied')
