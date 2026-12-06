#!/usr/bin/env python3
import argparse
import array
import math
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))
sys.path.insert(0, SCRIPT_DIR)
import audio_common as ac
import test_audio as ta

VERILOG_SOURCES = [s for s in ta.VERILOG_SOURCES if not s.startswith('test/')] + ['test/audio/tb_synth.v']


def run_sim(ticks_bin, tmp_dir, n_ticks):
    os.makedirs(os.path.dirname(ticks_bin), exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)
    vvp_path = os.path.join(tmp_dir, 'tb_synth.vvp')
    cmd = ['iverilog', '-g2005', '-Wall', '-o', vvp_path] + [os.path.join(ROOT_DIR, s) for s in VERILOG_SOURCES]
    subprocess.run(cmd, check=True, cwd=ROOT_DIR)
    proc = subprocess.run(['vvp', vvp_path, '+OUT=' + ticks_bin, '+TICKS=%d' % n_ticks],
                          check=True, cwd=ROOT_DIR, text=True, capture_output=True)
    sys.stdout.write(''.join(l + '\n' for l in proc.stdout.splitlines() if l.startswith('SYNTH')))
    if 'SYNTH_UNIT: PASS' not in proc.stdout or 'SYNTH_TB: PASS' not in proc.stdout:
        raise RuntimeError('synth testbench failed')


def load_ticks(path):
    with open(path, 'rb') as f:
        raw = f.read()
    b0 = raw[0::2]
    period = raw[1::2]
    start = bytes((b >> 7) & 1 for b in b0)
    square = bytes((b >> 6) & 1 for b in b0)
    pulse = bytes((b >> 5) & 1 for b in b0)
    amp = bytes(b & 31 for b in b0)
    return start, square, pulse, amp, period


def rising_edges(bits, lo, hi):
    return [t for t in range(max(lo, 1), hi) if bits[t] and not bits[t - 1]]


def check_notes(start, square, pulse, amp, period):
    n = len(start)
    starts = [t for t in range(n) if start[t]] + [n]
    res = {'notes': 0, 'rests': 0, 'periods': 0, 'pitch_err': 0, 'width_err': 0,
           'env_reset_err': 0, 'env_rise_err': 0, 'rest_amp_err': 0,
           'pulse_at_start': 0, 'runts': 0, 'runt_level': 0.0,
           'square_runts': 0, 'duty_min': 1.0, 'duty_max': 0.0, 'end_level': []}
    for k in range(len(starts) - 1):
        a = starts[k] + 1
        b = starts[k + 1]
        if b - a < 8:
            continue
        f = period[a]
        if pulse[starts[k]] or pulse[a]:
            res['pulse_at_start'] += 1
        if f == 0:
            res['rests'] += 1
            if any(pulse[a:b]):
                res['pitch_err'] += 1
            if any(amp[a:b]):
                res['rest_amp_err'] += 1
            continue
        res['notes'] += 1
        if amp[a] != 21:
            res['env_reset_err'] += 1
        for t in range(a + 1, b):
            if amp[t] > amp[t - 1]:
                res['env_rise_err'] += 1
        res['end_level'].append(amp[b - 1] / 21.0)
        p = f + 1
        quarter = (f >> 1) + (f >> 2)
        w_exp = f - quarter
        res['duty_min'] = min(res['duty_min'], w_exp / p)
        res['duty_max'] = max(res['duty_max'], w_exp / p)
        pr = rising_edges(pulse, a, b)
        sr = rising_edges(square, a, b)
        for edges in (pr, sr):
            for i in range(1, len(edges)):
                res['periods'] += 1
                if edges[i] - edges[i - 1] != p:
                    res['pitch_err'] += 1
        for t0 in pr:
            w = 0
            while t0 + w < n and pulse[t0 + w]:
                w += 1
            if w != w_exp:
                if t0 + w >= b - 4:
                    res['runts'] += 1
                    res['runt_level'] = max(res['runt_level'], amp[t0] / 21.0)
                else:
                    res['width_err'] += 1
        last_sq = [t for t in sr if t + 1 < b]
        if last_sq:
            t0 = last_sq[-1]
            w = 0
            while t0 + w < n and square[t0 + w]:
                w += 1
            if w != f - (f >> 1) + 1:
                res['square_runts'] += 1
    return res


def render_bipolar(levels, wav_path, tick_hz=ac.CHIP_TICK_HZ, sr=ac.OUT_SR, amp=16000):
    scale = tick_hz / sr
    n_out = int(len(levels) / scale)
    last = len(levels) - 1
    x = array.array('d', (levels[min(last, int(i * scale))] for i in range(n_out)))
    out = array.array('h', (max(-32768, min(32767, int(round(v * amp)))) for v in x))
    if sys.byteorder != 'little':
        out.byteswap()
    ac.write_wav_pcm16(wav_path, sr, out.tobytes(), channels=1)
    return x


def lowpass(x, sr, hz):
    a = 1.0 - math.exp(-2.0 * math.pi * hz / sr)
    y = array.array('d', bytes(8 * len(x)))
    acc = 0.0
    for i, v in enumerate(x):
        acc += a * (v - acc)
        y[i] = acc
    return y


def main():
    ap = argparse.ArgumentParser(description='Enhanced audio mode (ui[2] = 1) checks')
    ap.add_argument('--ref-json', default=os.path.join(SCRIPT_DIR, 'tt03_reference_notes.json'))
    ap.add_argument('--out-dir', default=os.path.join(SCRIPT_DIR, 'out'))
    ap.add_argument('--no-sim', action='store_true')
    ap.add_argument('--ticks', type=int, default=2628840)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ticks_bin = os.path.join(args.out_dir, 'synth_ticks.bin')
    tmp_dir = os.path.join(ROOT_DIR, '.scratch', 'audio')
    if not os.path.isdir(os.path.join(ROOT_DIR, '.scratch')):
        tmp_dir = args.out_dir
    if not args.no_sim or not os.path.exists(ticks_bin):
        run_sim(ticks_bin, tmp_dir, args.ticks)

    start, square, pulse, amp, period = load_ticks(ticks_bin)
    failures = []

    nc = check_notes(start, square, pulse, amp, period)
    ends = sorted(nc['end_level'])
    print('NOTES: %d notes + %d rests, %d periods checked, pitch errors=%d, pulse width errors=%d' % (
        nc['notes'], nc['rests'], nc['periods'], nc['pitch_err'], nc['width_err']))
    print('PULSE: duty %.1f%%..%.1f%% (first quarter of tone_period+1 ticks), pulse high at a note start=%d' % (
        100 * nc['duty_min'], 100 * nc['duty_max'], nc['pulse_at_start']))
    print('ENVELOPE: reset errors=%d, rises inside a note=%d, rest amp errors=%d, end level min=%.2f median=%.2f max=%.2f' % (
        nc['env_reset_err'], nc['env_rise_err'], nc['rest_amp_err'], ends[0], ends[len(ends) // 2], ends[-1]))
    print('NOTE ENDS: cut pulses=%d (level <= %.2f) vs cut square half-waves=%d in mode 0' % (
        nc['runts'], nc['runt_level'], nc['square_runts']))
    for key in ('pitch_err', 'width_err', 'env_reset_err', 'env_rise_err', 'rest_amp_err', 'pulse_at_start'):
        if nc[key]:
            failures.append('%s=%d' % (key, nc[key]))
    if nc['notes'] < 800:
        failures.append('only %d notes' % nc['notes'])

    # Render both modes as differential pin voltage (-1..+1, 0 = exact mid-rail 64/128)
    sq_levels = [1.0 if b else -1.0 for b in square]
    en_levels = [((3 * a) if p else (-a)) / 64.0 for p, a in zip(pulse, amp)]
    sq_wav = os.path.join(args.out_dir, 'synth_square.wav')
    en_wav = os.path.join(args.out_dir, 'synth_enhanced.wav')
    sq_x = render_bipolar(sq_levels, sq_wav)
    en_x = render_bipolar(en_levels, en_wav)
    sr = ac.OUT_SR
    print('RENDER: %s, %s (%.3f s)' % (sq_wav, en_wav, len(en_x) / sr))

    # DC check (<5 Hz, well below 77 Hz bass fundamental)
    for name, x in (('square', sq_x), ('enhanced', en_x)):
        lp = lowpass(x, sr, 5.0)
        hi_i = min(len(lp), int(215.0 * sr))
        mid = lp[int(1.0 * sr):hi_i]
        mean_v = sum(mid) / len(mid)
        print('DC (<5 Hz) %s: mean=%+.4f min=%+.4f max=%+.4f pp=%.4f of full scale' % (
            name, mean_v, min(mid), max(mid), max(mid) - min(mid)))
    en_dc_mean = sum(en_x) / len(en_x)
    print('DC_OVERALL enhanced: mean=%+.5f of full scale' % en_dc_mean)
    if abs(en_dc_mean) > 0.02:
        failures.append('dc mean %.4f' % en_dc_mean)

    # Pitch check directly via ac.track_pitch_wav (no high-pass needed because signal is zero-DC!)
    ref_dur, _, ref_midi, ref_notes = ta.load_ref_json(args.ref_json)
    _, _, sq_midi, _ = ac.track_pitch_wav(sq_wav)
    _, _, en_midi, _ = ac.track_pitch_wav(en_wav)
    n = min(len(sq_midi), len(en_midi))
    same = sum(1 for i in range(n) if sq_midi[i] == en_midi[i])
    active = sum(1 for i in range(n) if sq_midi[i] or en_midi[i])
    same_active = sum(1 for i in range(n) if (sq_midi[i] or en_midi[i]) and sq_midi[i] == en_midi[i])
    print('MODE0_VS_MODE1: frame pitch match all=%.2f%% active=%.2f%%' % (
        100.0 * same / n, 100.0 * same_active / max(1, active)))

    en_notes = ac.extract_notes(en_midi)
    align = ac.align_pitch_tracks(en_midi, ref_midi)
    ev = ac.evaluate_alignment(en_midi, ref_midi, en_notes, ref_notes, align['tempo_ratio'], align['offset_s'])
    print('REFERENCE: %s (dur=%.3fs, notes=%d)' % (args.ref_json, ref_dur, ev['ref_notes']))
    print('ALIGNMENT: tempo_ratio=%.6f offset=%.4fs xcorr=%.5f' % (
        align['tempo_ratio'], align['offset_s'], align['xcorr']))
    print('NOTES_VS_TT03: match_all=%.2f%% match_active=%.2f%% onsets=%d/%d (%.2f%%)' % (
        ev['match_all_pct'], ev['match_active_pct'], ev['matched_onsets'], ev['ref_notes'], ev['onset_match_pct']))
    print('ONSET_ERR: median=%.2f ms p95=%.2f ms max=%.2f ms, mismatch sections=%d' % (
        ev['onset_err_median_ms'], ev['onset_err_p95_ms'], ev['onset_err_max_ms'], len(ev['mismatch_sections'])))
    if ev['match_all_pct'] < ta.MIN_NOTE_MATCH_PCT or ev['match_active_pct'] < ta.MIN_NOTE_MATCH_PCT:
        failures.append('note match %.2f%%/%.2f%%' % (ev['match_all_pct'], ev['match_active_pct']))
    if ev['onset_match_pct'] < ta.MIN_ONSET_MATCH_PCT:
        failures.append('onsets %.2f%%' % ev['onset_match_pct'])
    if ev['onset_err_median_ms'] > ta.MAX_ONSET_MEDIAN_MS or ev['onset_err_p95_ms'] > ta.MAX_ONSET_P95_MS:
        failures.append('onset error %.2f/%.2f ms' % (ev['onset_err_median_ms'], ev['onset_err_p95_ms']))
    if not (ta.MIN_TEMPO_RATIO <= align['tempo_ratio'] <= ta.MAX_TEMPO_RATIO) or abs(align['offset_s']) > ta.MAX_OFFSET_S:
        failures.append('alignment %.6f %.4fs' % (align['tempo_ratio'], align['offset_s']))
    if len(ev['mismatch_sections']) > ta.MAX_MISMATCH_SECTIONS:
        failures.append('mismatch sections %d' % len(ev['mismatch_sections']))

    if failures:
        print('SYNTH_TEST: FAIL (%s)' % ', '.join(failures))
        return 1
    print('SYNTH_TEST: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
