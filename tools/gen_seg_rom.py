#!/usr/bin/env python3
"""Generate the segment-scheduled Bad Apple video ROMs.

Reads .scratch/ref/compress/best.npz (or another npz with the same keys:
frames, ids, durations, frame_ids, starts) and writes:

  src/video_rom.v      N stored 16x12 one-bit frames, address {frame,row}
  src/schedule_rom.v   S segments, each {frame_id, duration}
  src/video_core.v     only the generated widths block (FRAME_BITS,
                       SEG_BITS, DUR_BITS) between its BEGIN/END markers
  tools/video_params.json  geometry, schedule, frames and accuracy summary

Widths come from the data: frame id bits = clog2(frames), segment index
bits = clog2(segments), duration bits = clog2(longest duration + 1).  The
committed design (best.npz) is 56 frames / 237 segments: 6, 8 and 8 bits.

--encoding picks the video ROM form; both have the same ports and return the
same plain row.  'direct' (default, the committed design) is one case on
{frame,row}.  'hdelta' is frame-banked horizontal delta: each frame is a
12-entry conditional chain on row storing d[0] = row[0], d[x] = row[x] ^
row[x-1], the frame id selects the bank and a 15-XOR prefix chain rebuilds
the row.  For the 104-frame floor80 design the whole flattened top is
57.1k um2 against 61.0k for 'direct'.

The picture is plain 16x12 blocks, each 40x40 VGA pixels, so a stored frame
fills the whole 640x480 active area with no Scale2x step.

The Python reference renderer is render_vga_frame_from_params (one segment)
and render_vga_frame_at_tick (one 12 kHz song tick).  Both match
src/video_core.v pixel for pixel.

Timing note: one moment is 400 song ticks by design, but the real song enable
is 25,175,000 / 2098 Hz, so a moment averages 400 - 50/3147 ticks.  The RTL
therefore shortens one moment by one tick every time a 50/3147 phase
accumulator wraps, which makes the start tick of moment k exactly
floor(k * 1258750 / 3147) = int(k / 30 * 25175000 / 2098).

Display latch and lead: the RTL latches the segment's frame once per VGA
frame (vy 522, 2400 clocks before the next frame starts), so a change reaches
the screen up to one VGA frame late.  Every segment boundary therefore fires
LEAD_TICKS song ticks early.  segment_for_tick models the RTL segment register
(with the lead) and segment_on_screen models the picture of the VGA frame
being scanned out at a given clock (with the latch).  The 'accuracy_chip'
summary scores the picture on screen at t = k/30 s, which is what the chip
shows; it must match 'accuracy' (the schedule itself) moment for moment.

Uses only the Python standard library.  The npz reader understands the small
subset of the .npy format that best.npz uses (uint8 and int64, C order).
"""

import argparse
import ast
import bisect
import json
import os
import struct
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CLOCK_HZ = 25175000
SONG_DIV = 2098
SONG_TICK_HZ = 12000
SONG_DURATION_S = 219.07
N_SRC = 6562
N_MOMENTS = 6572
SRC_W = 80
SRC_H = 60
BYTES_PER_FRAME = (SRC_W * SRC_H) // 8

COARSE_W = 16
COARSE_H = 12
VGA_W = 640
VGA_H = 480
SCALE = 40
X_OFF = 0
Y_OFF = 0
DISP_W = COARSE_W * SCALE
DISP_H = COARSE_H * SCALE

# Moment boundaries: start of moment k is floor(k * MOMENT_NUM / MOMENT_DEN).
# MOMENT_NUM / MOMENT_DEN = 25175000 / (2098 * 30) = 400 - 50/3147.
MOMENT_NUM = 1258750
MOMENT_DEN = 3147
MOMENT_PHASE_MAX = MOMENT_DEN
MOMENT_PHASE_STEP = 50

# Segment boundaries fire LEAD_TICKS song ticks before their moment boundary
# (src/video_core.v LEAD_TICKS).  The picture latch at vy 522 is LATCH_CLKS
# clocks before the VGA frame it feeds; a VGA frame is VGA_FRAME_CLKS clocks.
LEAD_TICKS = 300
VGA_FRAME_CLKS = 800 * 525
LATCH_CLKS = 800 * (525 - 522)

DEFAULT_NPZ = os.path.join(ROOT, '.scratch', 'ref', 'compress', 'best.npz')
DEFAULT_SOURCE = os.path.join(ROOT, '.scratch', 'study', 'badapple80x60.bin')
DEFAULT_VERILOG = os.path.join(ROOT, 'src', 'video_rom.v')
DEFAULT_SCHEDULE = os.path.join(ROOT, 'src', 'schedule_rom.v')
DEFAULT_JSON = os.path.join(ROOT, 'tools', 'video_params.json')
DEFAULT_CORE = os.path.join(ROOT, 'src', 'video_core.v')


def clog2(n):
    # Bits needed to index n values (at least 1).
    return max(1, (int(n) - 1).bit_length())


# ---------------------------------------------------------------------------
# Minimal .npz reader (no numpy dependency)


def _npy_values(data):
    if data[:6] != b'\x93NUMPY':
        raise ValueError('not an npy payload')
    major = data[6]
    if major == 1:
        hlen = struct.unpack('<H', data[8:10])[0]
        start = 10
    elif major in (2, 3):
        hlen = struct.unpack('<I', data[8:12])[0]
        start = 12
    else:
        raise ValueError('unsupported npy version %d' % major)
    meta = ast.literal_eval(data[start:start + hlen].decode('latin1'))
    if meta.get('fortran_order'):
        raise ValueError('Fortran order is not supported')
    shape = tuple(meta['shape'])
    descr = meta['descr']
    count = 1
    for dim in shape:
        count *= dim
    payload = data[start + hlen:]
    if descr in ('|u1', '<u1', 'u1'):
        vals = list(payload[:count])
    elif descr in ('<i8', '|i8', 'i8'):
        vals = list(struct.unpack('<%dq' % count, payload[:8 * count]))
    elif descr in ('<i4', '|i4', 'i4'):
        vals = list(struct.unpack('<%di' % count, payload[:4 * count]))
    else:
        raise ValueError('unsupported dtype %s' % descr)
    return shape, vals


def _reshape(vals, shape):
    if len(shape) == 1:
        return list(vals)
    stride = len(vals) // shape[0]
    return [_reshape(vals[i * stride:(i + 1) * stride], shape[1:])
            for i in range(shape[0])]


def load_npz(path):
    out = {}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if not name.endswith('.npy'):
                continue
            shape, vals = _npy_values(zf.read(name))
            out[name[:-4]] = _reshape(vals, shape)
    return out


# ---------------------------------------------------------------------------
# Timing model shared with src/video_core.v


def moment_start_tick(k):
    return (int(k) * MOMENT_NUM) // MOMENT_DEN


def moment_for_tick(tick):
    # Largest k with moment_start_tick(k) <= tick.
    return ((int(tick) + 1) * MOMENT_DEN - 1) // MOMENT_NUM


def rtl_moment_for_tick(tick):
    # Moment counter of the RTL after `tick` song ticks (boundaries LEAD_TICKS early).
    return moment_for_tick(int(tick) + LEAD_TICKS)


def vga_frame_at_clock(clk):
    # VGA frame being scanned out at clock `clk` after reset.  Frame 0 shows
    # segment 0 (rom_kf resets to its frame) but the simulators do not capture
    # it, so it maps to frame 1, which shows the same segment.
    return max(1, int(clk) // VGA_FRAME_CLKS)


def tick_at_clock(clk):
    return int(clk) // SONG_DIV


def build_params(npz, source_path=None):
    frames = npz['frames']
    ids = npz['ids']
    durations = npz['durations']
    frame_ids = npz['frame_ids']
    starts = npz['starts']

    n_frames = len(frames)
    n_seg = len(durations)
    if len(frame_ids) != n_seg or len(starts) != n_seg:
        raise ValueError('schedule arrays disagree')
    if len(ids) != N_MOMENTS:
        raise ValueError('expected %d moments, got %d' % (N_MOMENTS, len(ids)))
    if sum(int(d) for d in durations) != N_MOMENTS:
        raise ValueError('durations do not add up to %d moments' % N_MOMENTS)
    if min(int(d) for d in durations) < 1:
        raise ValueError('every segment must last at least one moment')
    if max(int(f) for f in frame_ids) >= n_frames or min(int(f) for f in frame_ids) < 0:
        raise ValueError('a frame id points outside the stored frames')

    # Check that the run table reproduces the per-moment ids exactly.
    moment = 0
    for j in range(n_seg):
        dur = int(durations[j])
        fid = int(frame_ids[j])
        if int(starts[j]) != moment:
            raise ValueError('segment %d start mismatch' % j)
        for k in range(moment, moment + dur):
            if int(ids[k]) != fid:
                raise ValueError('segment %d does not match ids[%d]' % (j, k))
        moment += dur

    coarse_rows = []
    for fidx in range(n_frames):
        rows = []
        for y in range(COARSE_H):
            val = 0
            for x in range(COARSE_W):
                if int(frames[fidx][y][x]) & 1:
                    val |= 1 << x
            rows.append(val)
        coarse_rows.append(rows)

    params = {
        'design': 'seg%d-plain' % n_frames,
        'clock_hz': CLOCK_HZ,
        'song_div': SONG_DIV,
        'song_tick_hz': SONG_TICK_HZ,
        'song_duration_s': SONG_DURATION_S,
        'source_frames': N_SRC,
        'moments': N_MOMENTS,
        'stored_frames': n_frames,
        'segments': n_seg,
        'frame_id_bits': clog2(n_frames),
        'seg_bits': clog2(n_seg),
        'dur_bits': clog2(max(int(d) for d in durations) + 1),
        'coarse_width': COARSE_W,
        'coarse_height': COARSE_H,
        'vga_width': VGA_W,
        'vga_height': VGA_H,
        'vga_scale': SCALE,
        'vga_x_off': X_OFF,
        'vga_y_off': Y_OFF,
        'vga_disp_w': DISP_W,
        'vga_disp_h': DISP_H,
        'ticks_per_moment': 400,
        'moment_num': MOMENT_NUM,
        'moment_den': MOMENT_DEN,
        'moment_phase_max': MOMENT_PHASE_MAX,
        'moment_phase_step': MOMENT_PHASE_STEP,
        'durations': [int(d) for d in durations],
        'frame_ids': [int(f) for f in frame_ids],
        'starts': [int(s) for s in starts],
        'coarse_rows': coarse_rows,
    }
    params['lead_ticks'] = LEAD_TICKS
    params['vga_frame_clks'] = VGA_FRAME_CLKS
    params['latch_clks'] = LATCH_CLKS
    off = [k for k in range(N_MOMENTS)
           if segment_on_screen(params, moment_clock(k)) != schedule_segment(params, k)]
    if off:
        raise ValueError('picture on screen differs from the schedule at %d moments, first %s'
                         % (len(off), off[:10]))
    if source_path and os.path.exists(source_path):
        params['accuracy'] = score_source(params, source_path)
        params['accuracy_chip'] = score_source(params, source_path, chip=True)
    return params


# ---------------------------------------------------------------------------
# Quality scoring (same contract as verify_best.py, linear block form)


def _block_counts(rows80):
    counts = []
    for by in range(COARSE_H):
        row_counts = [0] * COARSE_W
        for sy in range(5):
            row = rows80[by * 5 + sy]
            for bx in range(COARSE_W):
                x0 = bx * 5
                shift = SRC_W - (x0 + 5)
                row_counts[bx] += ((row >> shift) & 0x1f).bit_count()
        counts.append(row_counts)
    return counts


def moment_clock(k):
    # Clock count at t = k / 30 s after reset.
    return (int(k) * CLOCK_HZ) // 30


def schedule_segment(params, k):
    j = bisect.bisect_right(params['starts'], k) - 1
    return max(0, min(len(params['starts']) - 1, j))


def score_source(params, source_path, chip=False):
    # chip=False scores the schedule (segment of moment k); chip=True scores
    # the picture the RTL has on screen at t = k / 30 s (lead and latch).
    with open(source_path, 'rb') as f:
        raw = f.read()
    if len(raw) != N_SRC * BYTES_PER_FRAME:
        raise ValueError('unexpected source size %d' % len(raw))

    frames = params['coarse_rows']
    frame_ids = params['frame_ids']
    starts = params['starts']
    durations = params['durations']

    def shown_frame(k):
        if chip:
            j = segment_on_screen(params, moment_clock(k))
        else:
            j = schedule_segment(params, k)
        return frames[frame_ids[j]]

    worst = 100.0
    worst_k = 0
    below = 0
    below80 = 0
    total_acc = 0.0
    accs = []
    for k in range(N_MOMENTS):
        src_idx = min(N_SRC - 1, int(k / 30.0 * N_SRC / SONG_DURATION_S))
        base = src_idx * BYTES_PER_FRAME
        src_rows = [int.from_bytes(raw[base + y * 10:base + y * 10 + 10], 'big')
                    for y in range(SRC_H)]
        counts = _block_counts(src_rows)
        shown = shown_frame(k)
        mism = 0
        for by in range(COARSE_H):
            bits = shown[by]
            crow = counts[by]
            for bx in range(COARSE_W):
                ones = crow[bx]
                if (bits >> bx) & 1:
                    mism += 25 - ones
                else:
                    mism += ones
        acc = 100.0 * (COARSE_W * COARSE_H * 25 - mism) / (COARSE_W * COARSE_H * 25)
        accs.append(acc)
        total_acc += acc
        if acc < worst:
            worst = acc
            worst_k = k
        if mism > 1200:
            below += 1
        if mism > 960:
            below80 += 1

    accs.sort()
    p10 = accs[len(accs) // 10]
    return {
        'mean': round(total_acc / N_MOMENTS, 4),
        'p10': round(p10, 4),
        'worst': round(worst, 4),
        'worst_moment': worst_k,
        'below75': below,
        'below80': below80,
        'moments': N_MOMENTS,
    }


# ---------------------------------------------------------------------------
# Renderers


def segment_for_tick(params, song_tick):
    # Segment register of the RTL after `song_tick` song ticks.
    k = rtl_moment_for_tick(song_tick)
    starts = params['starts']
    j = bisect.bisect_right(starts, k) - 1
    if j < 0:
        j = 0
    if j >= len(starts):
        j = len(starts) - 1
    return j


def segment_on_screen(params, clk):
    # Segment shown by the VGA frame being scanned out at clock `clk`: the
    # one latched LATCH_CLKS before that frame started.
    n = vga_frame_at_clock(clk)
    return segment_for_tick(params, tick_at_clock(n * VGA_FRAME_CLKS - LATCH_CLKS))


def render_vga_frame_from_params(params, seg):
    seg = max(0, min(len(params['frame_ids']) - 1, int(seg)))
    fid = params['frame_ids'][seg]
    rows = params['coarse_rows'][fid]
    scale = params['vga_scale']
    x_off = params['vga_x_off']
    y_off = params['vga_y_off']
    frame = []
    for vy in range(params['vga_height']):
        if vy < y_off or vy >= y_off + params['vga_disp_h']:
            frame.append(bytes(params['vga_width']))
            continue
        row_bits = rows[(vy - y_off) // scale]
        out = bytearray(params['vga_width'])
        for cx in range(params['coarse_width']):
            if (row_bits >> cx) & 1:
                x0 = x_off + cx * scale
                out[x0:x0 + scale] = b'\xff' * scale
        frame.append(bytes(out))
    return frame


def render_vga_frame_at_tick(params, song_tick):
    return render_vga_frame_from_params(params, segment_for_tick(params, song_tick))


# ---------------------------------------------------------------------------
# Verilog emission


def hdelta(v):
    return (v ^ (v << 1)) & 0xFFFF


def emit_video_rom(path, params, encoding='direct'):
    n_frames = params['stored_frames']
    fb = params['frame_id_bits']
    sb = params['seg_bits']
    aw = fb + 4
    lines = [
        '/*',
        ' * Auto-generated by tools/gen_seg_rom.py - DO NOT EDIT BY HAND.',
        ' * %d stored 16x12 one-bit frames, plain 40x40 VGA blocks.' % n_frames,
        ' * Address {frame[%d:0], row[3:0]} -> 16-bit row, bit x = column x.' % (fb - 1),
    ]
    if encoding == 'hdelta':
        lines.extend([
            ' * Encoding: frame-banked horizontal delta. Each frame is one 12-entry',
            ' * chain on row storing d[0]=row[0], d[x]=row[x]^row[x-1]; the frame id',
            ' * selects the bank and a 15-XOR prefix chain rebuilds the plain row, so',
            ' * data is the plain row exactly as in the direct ROM.',
        ])
    lines += [
        ' * SPDX-License-Identifier: Apache-2.0',
        ' */',
        '',
        '`default_nettype none',
        '',
        'module video_rom_cfg (',
        '    output wire [%d:0]  n_seg_m1,' % (sb - 1),
        '    output wire [4:0]  w_lo_m1,',
        '    output wire [4:0]  h_lo_m1,',
        '    output wire [15:0] w_mask,',
        '    output wire [5:0]  scale_m1,',
        '    output wire [9:0]  x_off,',
        '    output wire [9:0]  x_end,',
        '    output wire [9:0]  y_off,',
        '    output wire [9:0]  y_end',
        ');',
        '    assign n_seg_m1 = %d\'d%d;' % (sb, params['segments'] - 1),
        '    assign w_lo_m1  = 5\'d%d;' % (params['coarse_width'] - 1),
        '    assign h_lo_m1  = 5\'d%d;' % (params['coarse_height'] - 1),
        '    assign w_mask   = 16\'h%04x;' % ((1 << params['coarse_width']) - 1),
        '    assign scale_m1 = 6\'d%d;' % (params['vga_scale'] - 1),
        '    assign x_off    = 10\'d%d;' % params['vga_x_off'],
        '    assign x_end    = 10\'d%d;' % (params['vga_x_off'] + params['vga_disp_w']),
        '    assign y_off    = 10\'d%d;' % params['vga_y_off'],
        '    assign y_end    = 10\'d%d;' % (params['vga_y_off'] + params['vga_disp_h']),
        'endmodule',
        '',
        'module video_rom (',
        '    input  wire [%d:0] frame,' % (fb - 1),
        '    input  wire [3:0] row,',
        '    output wire [15:0] data',
        ');',
    ]
    if encoding == 'hdelta':
        _emit_hdelta_body(lines, params, fb)
        _write(path, lines)
        return
    lines += [
        '    wire [%d:0] addr = {frame, row};' % (aw - 1),
        '    reg [15:0] r;',
        '',
        '    always @(*) begin',
        '        case (addr)',
    ]
    for fidx in range(n_frames):
        for y in range(params['coarse_height']):
            addr = (fidx << 4) | y
            lines.append('            %d\'d%d: r = 16\'h%04x;'
                         % (aw, addr, params['coarse_rows'][fidx][y]))
    lines.extend([
        '            default: r = 16\'bx;',
        '        endcase',
        '    end',
        '    assign data = r;',
        'endmodule',
        '',
        '`default_nettype wire',
        '',
    ])
    _write(path, lines)


def _emit_hdelta_body(lines, params, fb):
    n_frames = params['stored_frames']
    # Each bank is a conditional chain on row, not a case: a case becomes one
    # small ROM per frame, and in the flattened design yosys then moves the
    # row register into every one of them (75.6k instead of 57.1k um2 for
    # the whole 104-frame design).
    for fidx in range(n_frames):
        rows = [hdelta(v) for v in params['coarse_rows'][fidx]]
        expr = '16\'h%04x' % rows[-1]
        for y in range(len(rows) - 2, -1, -1):
            expr = '(row == 4\'d%d) ? 16\'h%04x : %s' % (y, rows[y], expr)
        lines.append('    wire [15:0] b%d = %s;' % (fidx, expr))
    lines.extend(['    reg [15:0] d;', '    always @(*) begin', '        case (frame)'])
    for fidx in range(n_frames):
        lines.append('            %d\'d%d: d = b%d;' % (fb, fidx, fidx))
    lines.extend([
        '            default: d = 16\'bx;',
        '        endcase',
        '    end',
        '    // prefix XOR: data[x] = d[0] ^ ... ^ d[x]',
        '    wire [15:0] rec;',
        '    assign rec[0] = d[0];',
    ])
    for x in range(1, 16):
        lines.append('    assign rec[%d] = rec[%d] ^ d[%d];' % (x, x - 1, x))
    lines.extend([
        '    assign data = rec;',
        'endmodule',
        '',
        '`default_nettype wire',
        '',
    ])


def _write(path, lines):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w') as f:
        f.write('\n'.join(lines))


def emit_schedule_rom(path, params):
    fb = params['frame_id_bits']
    sb = params['seg_bits']
    db = params['dur_bits']
    ew = fb + db
    lines = [
        '/*',
        ' * Auto-generated by tools/gen_seg_rom.py - DO NOT EDIT BY HAND.',
        ' * %d display runs; segment[%d:0] -> {frame_id[%d:0], duration[%d:0]},'
        % (params['segments'], sb - 1, fb - 1, db - 1),
        ' * duration in 1/30 s moments.',
        ' * SPDX-License-Identifier: Apache-2.0',
        ' */',
        '',
        '`default_nettype none',
        '',
        'module schedule_rom (',
        '    input  wire [%d:0] seg,' % (sb - 1),
        '    output wire [%d:0] frame_id,' % (fb - 1),
        '    output wire [%d:0] dur' % (db - 1),
        ');',
        '    wire [%d:0] addr = seg;' % (sb - 1),
        '    reg [%d:0] r;' % (ew - 1),
        '',
        '    always @(*) begin',
        '        case (addr)',
    ]
    for j in range(params['segments']):
        val = (params['frame_ids'][j] << db) | params['durations'][j]
        lines.append('            %d\'d%d: r = %d\'b%s;'
                     % (sb, j, ew, format(val, '0%db' % ew)))
    lines.extend([
        '            default: r = %d\'bx;' % ew,
        '        endcase',
        '    end',
        '    assign {frame_id, dur} = r;',
        'endmodule',
        '',
        '`default_nettype wire',
        '',
    ])
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w') as f:
        f.write('\n'.join(lines))


WIDTHS_BEGIN = '  // BEGIN generated widths (tools/gen_seg_rom.py)\n'
WIDTHS_END = '  // END generated widths\n'


def patch_video_core(path, params):
    # Rewrite the generated widths block of src/video_core.v in place.
    with open(path) as f:
        text = f.read()
    a = text.index(WIDTHS_BEGIN) + len(WIDTHS_BEGIN)
    b = text.index(WIDTHS_END)
    block = (
        '  localparam integer FRAME_BITS = %d;   // stored frames: %d\n'
        '  localparam integer SEG_BITS   = %d;   // segments: %d\n'
        '  localparam integer DUR_BITS   = %d;   // longest segment: %d moments\n'
        % (params['frame_id_bits'], params['stored_frames'],
           params['seg_bits'], params['segments'],
           params['dur_bits'], max(params['durations'])))
    new = text[:a] + block + text[b:]
    if new != text:
        with open(path, 'w') as f:
            f.write(new)


# ---------------------------------------------------------------------------


def parse_args(argv):
    p = argparse.ArgumentParser(description='Generate the segment-scheduled video ROMs.')
    p.add_argument('--npz', default=DEFAULT_NPZ)
    p.add_argument('--source', default=DEFAULT_SOURCE,
                   help='80x60 source binary used for the accuracy summary')
    p.add_argument('--no-score', action='store_true',
                   help='skip the accuracy scan')
    p.add_argument('--out-verilog', default=DEFAULT_VERILOG)
    p.add_argument('--out-schedule', default=DEFAULT_SCHEDULE)
    p.add_argument('--out-json', default=DEFAULT_JSON)
    p.add_argument('--encoding', choices=('direct', 'hdelta'), default='direct',
                   help='video ROM form (same ports and rows)')
    p.add_argument('--name', help='design name stored in video_params.json')
    p.add_argument('--out-core', default=DEFAULT_CORE,
                   help='video_core.v whose generated widths block is rewritten')
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    npz = load_npz(args.npz)
    source = None if args.no_score else args.source
    params = build_params(npz, source)
    params['rom_encoding'] = args.encoding
    if args.name:
        params['design'] = args.name
    emit_video_rom(args.out_verilog, params, args.encoding)
    emit_schedule_rom(args.out_schedule, params)
    patch_video_core(args.out_core, params)
    with open(args.out_json, 'w') as f:
        json.dump(params, f, indent=2)
        f.write('\n')

    print('stored frames %d, segments %d, moments %d; widths frame %d, seg %d, dur %d'
          % (params['stored_frames'], params['segments'], params['moments'],
             params['frame_id_bits'], params['seg_bits'], params['dur_bits']))
    for key, label in (('accuracy', 'schedule'), ('accuracy_chip', 'on screen')):
        acc = params.get(key)
        if acc:
            print('%-9s mean %.4f p10 %.4f worst %.4f below75 %d below80 %d (worst moment %d)'
                  % (label, acc['mean'], acc['p10'], acc['worst'], acc['below75'],
                     acc['below80'], acc['worst_moment']))
    print('wrote %s, %s, %s, %s' % (args.out_verilog, args.out_schedule,
                                    args.out_core, args.out_json))
    return 0


if __name__ == '__main__':
    sys.exit(main())
