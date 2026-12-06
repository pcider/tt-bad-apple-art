import array
import math
import struct
import sys
import zlib

CHIP_CLK_HZ = 25175000.0
SONG_DIV = 2098.0
CHIP_TICK_HZ = CHIP_CLK_HZ / SONG_DIV
OUT_SR = 48000

HOP_S = 0.010
WIN_S = 0.032
MIN_FREQ_HZ = 55.0
MAX_FREQ_HZ = 1500.0
MIN_NOTE_S = 0.030

FONT_5X7 = {
    ' ': [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],
    '0': [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E],
    '1': [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
    '2': [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F],
    '3': [0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E],
    '4': [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02],
    '5': [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
    '6': [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E],
    '7': [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
    '8': [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E],
    '9': [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
    'A': [0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    'B': [0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E],
    'C': [0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E],
    'D': [0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C],
    'E': [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F],
    'F': [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10],
    'G': [0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F],
    'H': [0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    'I': [0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E],
    'K': [0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11],
    'L': [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F],
    'M': [0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11],
    'N': [0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11],
    'O': [0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    'P': [0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10],
    'Q': [0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D],
    'R': [0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11],
    'S': [0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E],
    'T': [0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04],
    'U': [0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    'V': [0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04],
    'W': [0x11, 0x11, 0x11, 0x15, 0x15, 0x15, 0x0A],
    'X': [0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11],
    'Y': [0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04],
    'Z': [0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F],
    '(': [0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02],
    ')': [0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08],
    '-': [0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00],
    '.': [0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C],
    ':': [0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00],
    '/': [0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10],
    '=': [0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00],
    '%': [0x19, 0x19, 0x02, 0x04, 0x08, 0x13, 0x13],
}


def read_ticks_bin(path):
    with open(path, 'rb') as f:
        raw = f.read()
    lut = [bytes((b >> k) & 1 for k in range(8)) for b in range(256)]
    return b''.join(lut[b] for b in raw)


def bits_to_runs(bits):
    n = len(bits)
    if n == 0:
        return []
    runs = []
    start = 0
    cur = bits[0]
    for i in range(1, n):
        v = bits[i]
        if v != cur:
            runs.append((start, i, cur))
            start = i
            cur = v
    runs.append((start, n, cur))
    return runs


def write_wav_pcm16(path, sr, pcm_bytes, channels=1):
    data_sz = len(pcm_bytes)
    byte_rate = sr * channels * 2
    block_align = channels * 2
    hdr = struct.pack(
        '<4sI4s4sIHHIIHH4sI',
        b'RIFF', 36 + data_sz, b'WAVE',
        b'fmt ', 16, 1, channels, sr, byte_rate, block_align, 16,
        b'data', data_sz,
    )
    with open(path, 'wb') as f:
        f.write(hdr)
        f.write(pcm_bytes)


def render_ticks_to_wav(bits, wav_path, tick_hz=CHIP_TICK_HZ, sr=OUT_SR, amp=16000):
    runs = bits_to_runs(bits)
    scale = sr / tick_hz
    hi = struct.pack('<h', amp)
    lo = struct.pack('<h', -amp)
    chunks = []
    prev_s = 0
    for _, end_t, val in runs:
        end_s = int(round(end_t * scale))
        cnt = end_s - prev_s
        if cnt > 0:
            chunks.append((hi if val else lo) * cnt)
            prev_s = end_s
    pcm = b''.join(chunks)
    write_wav_pcm16(wav_path, sr, pcm, channels=1)
    return prev_s


def read_wav_mono(path):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        raise ValueError('not a valid WAVE file: ' + path)
    pos = 12
    fmt = 0
    ch = 1
    sr = 0
    bits = 0
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        csz = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + csz]
        if cid == b'fmt ':
            fmt, ch, sr, _, _, bits = struct.unpack('<HHIIHH', body[:16])
        elif cid == b'data':
            if fmt == 1 and bits == 16:
                arr = array.array('h')
                arr.frombytes(body)
                if sys.byteorder != 'little':
                    arr.byteswap()
                if ch > 1:
                    arr = arr[::ch]
                return sr, arr, 32768.0
            if fmt == 3 and bits == 64:
                arr = array.array('d')
                arr.frombytes(body)
                if sys.byteorder != 'little':
                    arr.byteswap()
                if ch > 1:
                    arr = arr[::ch]
                return sr, arr, 1.0
            if fmt == 3 and bits == 32:
                arr = array.array('f')
                arr.frombytes(body)
                if sys.byteorder != 'little':
                    arr.byteswap()
                if ch > 1:
                    arr = arr[::ch]
                return sr, arr, 1.0
            raise ValueError('unsupported WAV format: fmt=%d bits=%d' % (fmt, bits))
        pos += 8 + csz + (csz & 1)
    raise ValueError('no data chunk in ' + path)


def find_zero_crossings(samples, sr):
    rising = []
    falling = []
    n = len(samples)
    if n < 2:
        return rising, falling
    inv_sr = 1.0 / sr
    prev = samples[0]
    for i in range(1, n):
        cur = samples[i]
        if prev <= 0.0 and cur > 0.0:
            frac = (-prev) / (cur - prev) if cur != prev else 0.0
            rising.append((i - 1 + frac) * inv_sr)
        elif prev >= 0.0 and cur < 0.0:
            frac = prev / (prev - cur) if cur != prev else 0.0
            falling.append((i - 1 + frac) * inv_sr)
        prev = cur
    return rising, falling


def find_crossings_from_bits(bits, tick_hz=CHIP_TICK_HZ):
    rising = []
    falling = []
    inv_hz = 1.0 / tick_hz
    prev = bits[0]
    for i in range(1, len(bits)):
        cur = bits[i]
        if cur != prev:
            if cur:
                rising.append(i * inv_hz)
            else:
                falling.append(i * inv_hz)
            prev = cur
    return rising, falling


def track_pitch_from_crossings(rising, falling, duration_s, hop_s=HOP_S, win_s=WIN_S):
    n_frames = int(duration_s / hop_s)
    min_p = 1.0 / MAX_FREQ_HZ
    max_p = 1.0 / MIN_FREQ_HZ

    periods = []
    for arr in (rising, falling):
        for k in range(len(arr) - 1):
            p = arr[k + 1] - arr[k]
            if min_p <= p <= max_p:
                mid = 0.5 * (arr[k] + arr[k + 1])
                periods.append((mid, p))
    periods.sort()

    raw_midi = [0] * n_frames
    freqs = [0.0] * n_frames
    half_w = 0.5 * win_s
    p_len = len(periods)
    lo_idx = 0
    hi_idx = 0

    for fi in range(n_frames):
        tc = (fi + 0.5) * hop_s
        t0 = tc - half_w
        t1 = tc + half_w
        while lo_idx < p_len and periods[lo_idx][0] < t0:
            lo_idx += 1
        while hi_idx < p_len and periods[hi_idx][0] <= t1:
            hi_idx += 1
        cnt = hi_idx - lo_idx
        if cnt < 2:
            continue
        span = periods[hi_idx - 1][0] - periods[lo_idx][0]
        ps = sorted(periods[k][1] for k in range(lo_idx, hi_idx))
        p_med = ps[cnt // 2]
        if span + p_med < 0.45 * win_s:
            continue
        f_hz = 1.0 / p_med
        freqs[fi] = f_hz
        raw_midi[fi] = int(round(69.0 + 12.0 * math.log2(f_hz / 440.0)))

    midi = list(raw_midi)
    for fi in range(1, n_frames - 1):
        a = raw_midi[fi - 1]
        b = raw_midi[fi]
        c = raw_midi[fi + 1]
        if a == c and b != a:
            midi[fi] = a
    return midi, freqs


def track_pitch_wav(path, hop_s=HOP_S, win_s=WIN_S):
    sr, samples, _ = read_wav_mono(path)
    dur_s = len(samples) / sr
    rising, falling = find_zero_crossings(samples, sr)
    midi, freqs = track_pitch_from_crossings(rising, falling, dur_s, hop_s=hop_s, win_s=win_s)
    return sr, dur_s, midi, freqs


def track_pitch_bits(bits, tick_hz=CHIP_TICK_HZ, hop_s=HOP_S, win_s=WIN_S):
    dur_s = len(bits) / tick_hz
    rising, falling = find_crossings_from_bits(bits, tick_hz=tick_hz)
    midi, freqs = track_pitch_from_crossings(rising, falling, dur_s, hop_s=hop_s, win_s=win_s)
    return dur_s, midi, freqs


def extract_notes(midi_track, hop_s=HOP_S, min_dur_s=MIN_NOTE_S):
    notes = []
    n = len(midi_track)
    i = 0
    while i < n:
        m = midi_track[i]
        if m == 0:
            i += 1
            continue
        j = i + 1
        while j < n and midi_track[j] == m:
            j += 1
        dur = (j - i) * hop_s
        if dur >= min_dur_s:
            notes.append({
                'start': round(i * hop_s, 4),
                'dur': round(dur, 4),
                'midi': m,
            })
        i = j
    return notes


def notes_to_track(notes, duration_s, hop_s=HOP_S):
    n_frames = int(math.ceil(duration_s / hop_s))
    track = [0] * n_frames
    for note in notes:
        i0 = max(0, int(round(note['start'] / hop_s)))
        i1 = min(n_frames, int(round((note['start'] + note['dur']) / hop_s)))
        m = int(note['midi'])
        for i in range(i0, i1):
            track[i] = m
    return track


def align_pitch_tracks(ours_midi, ref_midi, hop_s=HOP_S):
    n_o = len(ours_midi)
    n_r = len(ref_midi)

    def score_xcorr(ratio, off_frames, stride):
        s_o = 0.0
        s_r = 0.0
        s_oo = 0.0
        s_rr = 0.0
        s_or = 0.0
        cnt = 0
        exact = 0
        for jr in range(0, n_r, stride):
            io = int(round(jr * ratio + off_frames))
            if 0 <= io < n_o:
                vo = ours_midi[io]
                vr = ref_midi[jr]
                if vo == vr:
                    exact += 1
                s_o += vo
                s_r += vr
                s_oo += vo * vo
                s_rr += vr * vr
                s_or += vo * vr
                cnt += 1
        if cnt < 50:
            return -1.0, 0.0
        num = cnt * s_or - s_o * s_r
        den_o = cnt * s_oo - s_o * s_o
        den_r = cnt * s_rr - s_r * s_r
        if den_o <= 0.0 or den_r <= 0.0:
            return -1.0, 0.0
        r = num / math.sqrt(den_o * den_r)
        return r, exact / cnt

    # Coarse 1D offset search at ratio=1.0 (+/- 5s, stride 5 frames = 50 ms)
    best_off = 0.0
    best_r = -2.0
    for off in range(-500, 501, 5):
        r, _ = score_xcorr(1.0, off, 5)
        if r > best_r:
            best_r = r
            best_off = float(off)

    # Coarse 2D grid over ratio in [0.97, 1.03] and offset around best_off
    best_ratio = 1.0
    best_score = -2.0
    for ri in range(-30, 31):
        ratio = 1.0 + ri * 0.001
        for doff in range(-25, 26, 2):
            off = best_off + doff
            r, eq = score_xcorr(ratio, off, 5)
            sc = 0.5 * r + 0.5 * eq
            if sc > best_score:
                best_score = sc
                best_ratio = ratio
                best_off = off

    # Fine 2D refinement
    for step_r, step_o, span_r, span_o, stride in [
        (0.0002, 0.5, 10, 10, 2),
        (0.00004, 0.2, 8, 8, 1),
        (0.00001, 0.05, 6, 6, 1),
    ]:
        c_r = best_ratio
        c_o = best_off
        for ri in range(-span_r, span_r + 1):
            ratio = c_r + ri * step_r
            for oi in range(-span_o, span_o + 1):
                off = c_o + oi * step_o
                r, eq = score_xcorr(ratio, off, stride)
                sc = 0.5 * r + 0.5 * eq
                if sc > best_score:
                    best_score = sc
                    best_ratio = ratio
                    best_off = off

    final_r, _ = score_xcorr(best_ratio, best_off, 1)
    return {
        'tempo_ratio': best_ratio,
        'offset_s': best_off * hop_s,
        'xcorr': final_r,
    }


def evaluate_alignment(ours_midi, ref_midi, ours_notes, ref_notes, tempo_ratio, offset_s, hop_s=HOP_S):
    n_o = len(ours_midi)
    n_r = len(ref_midi)
    off_frames = offset_s / hop_s

    total_ov = 0
    match_all = 0
    active_ov = 0
    match_active = 0
    mismatch_runs = []
    cur_start = None

    for jr in range(n_r):
        io = int(round(jr * tempo_ratio + off_frames))
        if 0 <= io < n_o:
            vo = ours_midi[io]
            vr = ref_midi[jr]
            total_ov += 1
            eq = (vo == vr)
            if eq:
                match_all += 1
                if cur_start is not None:
                    if jr - cur_start >= 10:
                        mismatch_runs.append((round(cur_start * hop_s, 3), round(jr * hop_s, 3)))
                    cur_start = None
            else:
                if cur_start is None:
                    cur_start = jr
            if vr != 0 or vo != 0:
                active_ov += 1
                if eq:
                    match_active += 1
    if cur_start is not None and n_r - cur_start >= 10:
        mismatch_runs.append((round(cur_start * hop_s, 3), round(n_r * hop_s, 3)))

    # Map ours note onsets into reference time: t_ref = (t_ours - offset_s) / tempo_ratio
    mapped_ours = [((n['start'] - offset_s) / tempo_ratio, n['midi'], n['dur'] / tempo_ratio) for n in ours_notes]
    onset_errs_ms = []
    unmatched_ref = 0
    j_ptr = 0
    n_mo = len(mapped_ours)

    for rn in ref_notes:
        rt = rn['start']
        rm = rn['midi']
        while j_ptr < n_mo and mapped_ours[j_ptr][0] < rt - 0.15:
            j_ptr += 1
        best_err = None
        k = j_ptr
        while k < n_mo and mapped_ours[k][0] <= rt + 0.15:
            if mapped_ours[k][1] == rm:
                err = abs(mapped_ours[k][0] - rt)
                if best_err is None or err < best_err:
                    best_err = err
            k += 1
        if best_err is not None:
            onset_errs_ms.append(best_err * 1000.0)
        else:
            unmatched_ref += 1

    onset_errs_ms.sort()
    if onset_errs_ms:
        med_ms = onset_errs_ms[len(onset_errs_ms) // 2]
        p95_idx = min(len(onset_errs_ms) - 1, int(0.95 * len(onset_errs_ms)))
        p95_ms = onset_errs_ms[p95_idx]
        max_ms = onset_errs_ms[-1]
    else:
        med_ms = 999.0
        p95_ms = 999.0
        max_ms = 999.0

    # Refine tempo_ratio & offset_s using exact matched onset pairs (for reporting precision)
    return {
        'total_frames': total_ov,
        'active_frames': active_ov,
        'match_all_pct': 100.0 * match_all / max(1, total_ov),
        'match_active_pct': 100.0 * match_active / max(1, active_ov),
        'ref_notes': len(ref_notes),
        'ours_notes': len(ours_notes),
        'matched_onsets': len(onset_errs_ms),
        'unmatched_ref_onsets': unmatched_ref,
        'onset_match_pct': 100.0 * len(onset_errs_ms) / max(1, len(ref_notes)),
        'onset_err_median_ms': med_ms,
        'onset_err_p95_ms': p95_ms,
        'onset_err_max_ms': max_ms,
        'mismatch_sections': mismatch_runs,
    }


def crosscheck_sim_wav(ours_wav, sim_wav, cutoff_hz=4000.0):
    sr_o, x_o, sc_o = read_wav_mono(ours_wav)
    sr_s, x_s, sc_s = read_wav_mono(sim_wav)
    if sr_o != sr_s:
        raise ValueError('sample rate mismatch: %d vs %d' % (sr_o, sr_s))
    sr = sr_o
    a = 1.0 - math.exp(-2.0 * math.pi * cutoff_hz / sr)
    win = int(0.100 * sr)
    max_lag = 20
    results = []

    for t0 in [1.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0, 210.0]:
        s0 = int(t0 * sr)
        if s0 + win + max_lag >= min(len(x_o), len(x_s)):
            continue
        lp_o = []
        y = 0.0
        for i in range(s0 - max_lag - 64, s0 + win + max_lag):
            v = x_o[i] / sc_o
            y += a * (v - y)
            if i >= s0 - max_lag:
                lp_o.append(y)
        lp_s = []
        y = 0.0
        for i in range(s0 - 64, s0 + win):
            v = x_s[i] / sc_s
            y += a * (v - y)
            if i >= s0:
                lp_s.append(y)
        ms = sum(lp_s) / win
        lp_s = [v - ms for v in lp_s]
        ns = math.sqrt(sum(v * v for v in lp_s)) + 1e-12
        best_r = -2.0
        best_lag = 0
        for lag in range(-max_lag, max_lag + 1):
            off = max_lag + lag
            seg = lp_o[off:off + win]
            mo = sum(seg) / win
            dot = 0.0
            no = 0.0
            for p, q in zip(seg, lp_s):
                pm = p - mo
                dot += pm * q
                no += pm * pm
            r = dot / (math.sqrt(no) * ns + 1e-12)
            if r > best_r:
                best_r = r
                best_lag = lag
        results.append((t0, best_lag, best_r))
    return results


def write_ab_stereo_wav(ours_bits, ref_wav_path, out_wav_path, tempo_ratio, offset_s, tick_hz=CHIP_TICK_HZ):
    sr, ref_arr, ref_scale = read_wav_mono(ref_wav_path)
    n_ref = len(ref_arr)
    n_bits = len(ours_bits)

    # Precompute aligned ours bit transitions in reference sample coordinates:
    # t_ours = tempo_ratio * t_ref + offset_s  =>  tick = (tempo_ratio * (s / sr) + offset_s) * tick_hz
    amp = 16000
    r_gain = amp / (0.75 * ref_scale) if ref_scale == 1.0 else (amp / 16000.0)
    # Determine ref peak for fair volume match
    ref_peak = max(abs(min(ref_arr)), abs(max(ref_arr)))
    r_gain = amp / ref_peak if ref_peak > 0 else 0.0

    # Build stereo PCM16 in chunks for speed and low memory
    chunk_sz = 48000
    scale_tick = tempo_ratio * tick_hz / sr
    base_tick = offset_s * tick_hz
    buf = array.array('h')

    # Check if ref is fast-path float/int
    with open(out_wav_path, 'wb') as f:
        data_sz = n_ref * 4
        hdr = struct.pack(
            '<4sI4s4sIHHIIHH4sI',
            b'RIFF', 36 + data_sz, b'WAVE',
            b'fmt ', 16, 1, 2, sr, sr * 4, 4, 16,
            b'data', data_sz,
        )
        f.write(hdr)
        for s0 in range(0, n_ref, chunk_sz):
            s1 = min(n_ref, s0 + chunk_sz)
            out = array.array('h', [0]) * (2 * (s1 - s0))
            idx = 0
            for s in range(s0, s1):
                ti = int(s * scale_tick + base_tick)
                if 0 <= ti < n_bits:
                    lv = amp if ours_bits[ti] else -amp
                else:
                    lv = 0
                rv = int(ref_arr[s] * r_gain)
                if rv > 32767:
                    rv = 32767
                elif rv < -32768:
                    rv = -32768
                out[idx] = lv
                out[idx + 1] = rv
                idx += 2
            if sys.byteorder != 'little':
                out.byteswap()
            f.write(out.tobytes())
    return n_ref / sr


def fft_radix2(re, im):
    n = len(re)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            re[i], re[j] = re[j], re[i]
            im[i], im[j] = im[j], im[i]
    length = 2
    while length <= n:
        ang = -2.0 * math.pi / length
        w_re = math.cos(ang)
        w_im = math.sin(ang)
        half = length >> 1
        for i in range(0, n, length):
            u_re = 1.0
            u_im = 0.0
            for k in range(half):
                a = i + k
                b = a + half
                t_re = re[b] * u_re - im[b] * u_im
                t_im = re[b] * u_im + im[b] * u_re
                re[b] = re[a] - t_re
                im[b] = im[a] - t_im
                re[a] += t_re
                im[a] += t_im
                u_re, u_im = u_re * w_re - u_im * w_im, u_re * w_im + u_im * w_re
        length <<= 1


def compute_spectrogram_cols(samples, sr, dur_s, n_cols, scale=1.0, n_fft=512, decim=8):
    # Downsample by decim via boxcar average inside each column's FFT window
    n_samp = len(samples)
    eff_sr = sr / decim
    win = [0.5 * (1.0 - math.cos(2.0 * math.pi * k / (n_fft - 1))) for k in range(n_fft)]
    bins = n_fft // 2
    cols = []
    inv_ds = 1.0 / (decim * scale)
    for c in range(n_cols):
        t = (c + 0.5) * dur_s / n_cols
        center = int(t * sr)
        start = center - (n_fft * decim) // 2
        re = [0.0] * n_fft
        im = [0.0] * n_fft
        for k in range(n_fft):
            p0 = start + k * decim
            if 0 <= p0 and p0 + decim <= n_samp:
                acc = 0.0
                for d in range(decim):
                    acc += samples[p0 + d]
                re[k] = acc * inv_ds * win[k]
        fft_radix2(re, im)
        mag = [math.log10(math.hypot(re[b], im[b]) + 1e-6) for b in range(bins)]
        cols.append(mag)
    return cols, eff_sr


def colormap_inferno(v):
    if v <= 0.0:
        return 8, 6, 18
    if v >= 1.0:
        return 252, 250, 180
    stops = [
        (0.00, (8, 6, 18)),
        (0.25, (66, 15, 110)),
        (0.50, (165, 44, 96)),
        (0.75, (237, 121, 53)),
        (1.00, (252, 250, 180)),
    ]
    for k in range(len(stops) - 1):
        t0, c0 = stops[k]
        t1, c1 = stops[k + 1]
        if t0 <= v <= t1:
            f = (v - t0) / (t1 - t0)
            return (
                int(c0[0] + f * (c1[0] - c0[0])),
                int(c0[1] + f * (c1[1] - c0[1])),
                int(c0[2] + f * (c1[2] - c0[2])),
            )
    return 252, 250, 180


def draw_text(img, w, h, x, y, text, rgb=(235, 235, 240)):
    cx = x
    for ch in text.upper():
        glyph = FONT_5X7.get(ch, FONT_5X7[' '])
        for row_i, bits in enumerate(glyph):
            py = y + row_i
            if 0 <= py < h:
                for col_i in range(5):
                    if bits & (1 << (4 - col_i)):
                        px = cx + col_i
                        if 0 <= px < w:
                            off = (py * w + px) * 3
                            img[off] = rgb[0]
                            img[off + 1] = rgb[1]
                            img[off + 2] = rgb[2]
        cx += 6


def png_chunk(tag, data):
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)


def write_rgb_png(path, w, h, rgb_bytes):
    sig = b'\x89PNG\r\n\x1a\n'
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw.extend(rgb_bytes[y * stride:(y + 1) * stride])
    idat = zlib.compress(bytes(raw), level=6)
    png = sig + png_chunk(b'IHDR', ihdr) + png_chunk(b'IDAT', idat) + png_chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(png)


def render_spectrogram_png(ours_wav, ref_wav, out_png, tempo_ratio, offset_s, max_freq_hz=2500.0):
    sr_o, x_o, _ = read_wav_mono(ours_wav)
    sr_r, x_r, _ = read_wav_mono(ref_wav)
    dur_r = len(x_r) / sr_r
    peak_o = max(abs(min(x_o)), abs(max(x_o))) or 1.0
    peak_r = max(abs(min(x_r)), abs(max(x_r))) or 1.0

    n_cols = 460
    n_fft = 512
    decim = 8
    eff_sr = sr_r / decim
    max_bin = min(n_fft // 2 - 1, int(round(max_freq_hz * n_fft / eff_sr)))
    panel_h = 240

    # Compute ref spectrogram over 0..dur_r
    ref_cols, _ = compute_spectrogram_cols(x_r, sr_r, dur_r, n_cols, scale=peak_r, n_fft=n_fft, decim=decim)

    # Compute ours spectrogram at aligned timestamps t_ours = tempo_ratio * t_ref + offset_s
    win = [0.5 * (1.0 - math.cos(2.0 * math.pi * k / (n_fft - 1))) for k in range(n_fft)]
    bins = n_fft // 2
    n_o = len(x_o)
    ours_cols = []
    inv_ds = 1.0 / (decim * peak_o)
    for c in range(n_cols):
        t_ref = (c + 0.5) * dur_r / n_cols
        t_o = tempo_ratio * t_ref + offset_s
        center = int(t_o * sr_o)
        start = center - (n_fft * decim) // 2
        re = [0.0] * n_fft
        im = [0.0] * n_fft
        for k in range(n_fft):
            p0 = start + k * decim
            if 0 <= p0 and p0 + decim <= n_o:
                acc = 0.0
                for d in range(decim):
                    acc += x_o[p0 + d]
                re[k] = acc * inv_ds * win[k]
        fft_radix2(re, im)
        ours_cols.append([math.log10(math.hypot(re[b], im[b]) + 1e-6) for b in range(bins)])

    # Normalize each panel independently using 5th..99.5th percentile dB range
    def norm_bounds(cols):
        vals = [col[b] for col in cols for b in range(1, max_bin + 1)]
        vals.sort()
        lo = vals[int(0.10 * len(vals))]
        hi = vals[int(0.995 * len(vals))]
        return lo, max(lo + 1.0, hi)

    lo_o, hi_o = norm_bounds(ours_cols)
    lo_r, hi_r = norm_bounds(ref_cols)
    lo_all = min(lo_o, lo_r)
    hi_all = max(hi_o, hi_r)

    margin_l = 52
    margin_r = 24
    margin_t = 34
    margin_b = 38
    gap = 42
    w = margin_l + n_cols + gap + n_cols + margin_r
    h = margin_t + panel_h + margin_b
    img = bytearray([18, 18, 24] * (w * h))

    def set_px(px, py, rgb):
        if 0 <= px < w and 0 <= py < h:
            off = (py * w + px) * 3
            img[off] = rgb[0]
            img[off + 1] = rgb[1]
            img[off + 2] = rgb[2]

    def draw_panel(x0, cols, lo, hi, title):
        draw_text(img, w, h, x0, 12, title)
        for c in range(n_cols):
            col = cols[c]
            px = x0 + c
            for py_i in range(panel_h):
                frac = 1.0 - py_i / (panel_h - 1)
                bf = frac * max_bin
                b0 = int(bf)
                b1 = min(max_bin, b0 + 1)
                t = bf - b0
                val = col[b0] * (1.0 - t) + col[b1] * t
                nv = (val - lo) / (hi - lo)
                set_px(px, margin_t + py_i, colormap_inferno(nv))
        # Border
        border = (140, 145, 160)
        for x in range(x0 - 1, x0 + n_cols + 1):
            set_px(x, margin_t - 1, border)
            set_px(x, margin_t + panel_h, border)
        for y in range(margin_t - 1, margin_t + panel_h + 1):
            set_px(x0 - 1, y, border)
            set_px(x0 + n_cols, y, border)
        # X ticks every 30s
        for ts in range(0, int(dur_r) + 1, 30):
            tx = x0 + int(round(ts * n_cols / dur_r))
            for ty in range(margin_t + panel_h, margin_t + panel_h + 4):
                set_px(tx, ty, border)
            draw_text(img, w, h, tx - 6, margin_t + panel_h + 8, '%d' % ts)
        draw_text(img, w, h, x0 + n_cols // 2 - 24, margin_t + panel_h + 22, 'TIME (S)')
        # Y ticks every 500 Hz
        for fz in range(0, int(max_freq_hz) + 1, 500):
            ty = margin_t + panel_h - 1 - int(round(fz * (panel_h - 1) / max_freq_hz))
            for tx in range(x0 - 4, x0):
                set_px(tx, ty, border)
            draw_text(img, w, h, x0 - 34, ty - 3, '%4d' % fz)

    draw_panel(margin_l, ours_cols, lo_all, hi_all, 'OURS RTL (ALIGNED TO REF)')
    draw_panel(margin_l + n_cols + gap, ref_cols, lo_all, hi_all, 'REFERENCE (TT03-BAD-APPLE.WAV)')
    draw_text(img, w, h, 4, 12, 'HZ')

    write_rgb_png(out_png, w, h, bytes(img))
