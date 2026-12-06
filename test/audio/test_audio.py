#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))
sys.path.insert(0, SCRIPT_DIR)
import audio_common as ac

VERILOG_SOURCES = [
    'src/project.v',
    'src/player.v',
    'src/freq_db.v',
    'src/freq_db_2.v',
    'src/phrase_db.v',
    'src/phrase_db_2.v',
    'src/phrase_id_db.v',
    'src/vga_sync.v',
    'src/video_core.v',
    'src/video_rom.v',
    'src/audio_synth.v',
    'test/audio/tb_audio.v',
]

# Pass/fail thresholds
MIN_NOTE_MATCH_PCT = 98.0
MIN_ONSET_MATCH_PCT = 98.0
MAX_ONSET_MEDIAN_MS = 5.0
MAX_ONSET_P95_MS = 15.0
MIN_TEMPO_RATIO = 0.99
MAX_TEMPO_RATIO = 1.01
MAX_OFFSET_S = 0.10
MAX_MISMATCH_SECTIONS = 0
MIN_SIM_CORR = 0.99


def run_rtl_sim(ticks_bin, tmp_dir, n_ticks=2628840):
    os.makedirs(os.path.dirname(ticks_bin), exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)
    vvp_path = os.path.join(tmp_dir, 'tb_audio.vvp')
    cmd_compile = ['iverilog', '-g2005', '-Wall', '-o', vvp_path] + [
        os.path.join(ROOT_DIR, s) for s in VERILOG_SOURCES
    ]
    subprocess.run(cmd_compile, check=True, cwd=ROOT_DIR)
    cmd_run = ['vvp', vvp_path, '+OUT=' + ticks_bin, '+TICKS=%d' % n_ticks]
    proc = subprocess.run(cmd_run, check=True, cwd=ROOT_DIR, text=True, capture_output=True)
    sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if 'AUDIO_TB: PASS' not in proc.stdout:
        raise RuntimeError('RTL audio testbench failed')


def load_ref_json(path):
    with open(path, 'r') as f:
        data = json.load(f)
    hop_s = float(data.get('hop_s', ac.HOP_S))
    dur_s = float(data['duration_s'])
    notes = [{'start': n[0], 'dur': n[1], 'midi': int(n[2])} for n in data['notes']]
    midi_track = ac.notes_to_track(notes, dur_s, hop_s=hop_s)
    return dur_s, hop_s, midi_track, notes


def main():
    ap = argparse.ArgumentParser(description='Automated audio verification for tt_um_pcider_bad_apple_vga')
    ap.add_argument('--ref-json', default=os.path.join(SCRIPT_DIR, 'tt03_reference_notes.json'))
    ap.add_argument('--ref-wav', default='', help='Optional full reference WAV for local analysis')
    ap.add_argument('--sim-wav', default='', help='Optional full-chip 25.175 MHz Verilator WAV to cross-check')
    ap.add_argument('--out-dir', default=os.path.join(SCRIPT_DIR, 'out'))
    ap.add_argument('--no-sim', action='store_true', help='Reuse existing ours_ticks.bin instead of re-simulating')
    ap.add_argument('--ticks', type=int, default=2628840)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ticks_bin = os.path.join(args.out_dir, 'ours_ticks.bin')
    ours_wav = os.path.join(args.out_dir, 'ours.wav')
    tmp_dir = os.path.join(ROOT_DIR, '.scratch', 'audio')
    if not os.path.isdir(os.path.join(ROOT_DIR, '.scratch')):
        tmp_dir = args.out_dir

    if not args.no_sim or not os.path.exists(ticks_bin):
        run_rtl_sim(ticks_bin, tmp_dir, n_ticks=args.ticks)

    bits = ac.read_ticks_bin(ticks_bin)
    n_samples = ac.render_ticks_to_wav(bits, ours_wav, tick_hz=ac.CHIP_TICK_HZ, sr=ac.OUT_SR)
    print('RENDER: %s (%d samples, %.3fs @ %d Hz, chip tick=%.3f Hz)' % (
        ours_wav, n_samples, n_samples / ac.OUT_SR, ac.OUT_SR, ac.CHIP_TICK_HZ
    ))

    # Extract our pitch track and note list using the same WAV pitch tracker
    _, ours_dur, ours_midi, _ = ac.track_pitch_wav(ours_wav)
    ours_notes = ac.extract_notes(ours_midi)

    # Load reference (full WAV if supplied, otherwise compact JSON)
    full_wav_mode = bool(args.ref_wav and os.path.exists(args.ref_wav))
    if full_wav_mode:
        _, ref_dur, ref_midi, _ = ac.track_pitch_wav(args.ref_wav)
        ref_notes = ac.extract_notes(ref_midi)
        ref_label = args.ref_wav
    else:
        ref_dur, _, ref_midi, ref_notes = load_ref_json(args.ref_json)
        ref_label = args.ref_json

    align = ac.align_pitch_tracks(ours_midi, ref_midi)
    tempo_ratio = align['tempo_ratio']
    offset_s = align['offset_s']
    implied_ref_tick_hz = ac.CHIP_TICK_HZ * tempo_ratio

    ev = ac.evaluate_alignment(
        ours_midi, ref_midi, ours_notes, ref_notes, tempo_ratio, offset_s
    )

    print('REFERENCE: %s (dur=%.3fs, notes=%d)' % (ref_label, ref_dur, ev['ref_notes']))
    print('OURS: dur=%.3fs notes=%d' % (ours_dur, ev['ours_notes']))
    print('ALIGNMENT: tempo_ratio=%.6f (ref_tick=%.2f Hz vs chip %.2f Hz) offset=%.4fs (%.2f ms) xcorr=%.5f' % (
        tempo_ratio, implied_ref_tick_hz, ac.CHIP_TICK_HZ, offset_s, offset_s * 1000.0, align['xcorr']
    ))
    print('NOTES: match_all=%.2f%% match_active=%.2f%% onsets=%d/%d (%.2f%%)' % (
        ev['match_all_pct'], ev['match_active_pct'],
        ev['matched_onsets'], ev['ref_notes'], ev['onset_match_pct']
    ))
    print('ONSET_ERR: median=%.2f ms p95=%.2f ms max=%.2f ms' % (
        ev['onset_err_median_ms'], ev['onset_err_p95_ms'], ev['onset_err_max_ms']
    ))
    if ev['mismatch_sections']:
        print('MISMATCH_SECTIONS (>=100ms): %d -> %s' % (
            len(ev['mismatch_sections']), ev['mismatch_sections'][:10]
        ))
    else:
        print('MISMATCH_SECTIONS (>=100ms): none')

    failures = []
    if ev['match_all_pct'] < MIN_NOTE_MATCH_PCT:
        failures.append('match_all_pct %.2f%% < %.1f%%' % (ev['match_all_pct'], MIN_NOTE_MATCH_PCT))
    if ev['match_active_pct'] < MIN_NOTE_MATCH_PCT:
        failures.append('match_active_pct %.2f%% < %.1f%%' % (ev['match_active_pct'], MIN_NOTE_MATCH_PCT))
    if ev['onset_match_pct'] < MIN_ONSET_MATCH_PCT:
        failures.append('onset_match_pct %.2f%% < %.1f%%' % (ev['onset_match_pct'], MIN_ONSET_MATCH_PCT))
    if ev['onset_err_median_ms'] > MAX_ONSET_MEDIAN_MS:
        failures.append('onset_err_median %.2fms > %.1fms' % (ev['onset_err_median_ms'], MAX_ONSET_MEDIAN_MS))
    if ev['onset_err_p95_ms'] > MAX_ONSET_P95_MS:
        failures.append('onset_err_p95 %.2fms > %.1fms' % (ev['onset_err_p95_ms'], MAX_ONSET_P95_MS))
    if not (MIN_TEMPO_RATIO <= tempo_ratio <= MAX_TEMPO_RATIO):
        failures.append('tempo_ratio %.6f outside [%.2f, %.2f]' % (tempo_ratio, MIN_TEMPO_RATIO, MAX_TEMPO_RATIO))
    if abs(offset_s) > MAX_OFFSET_S:
        failures.append('offset %.4fs exceeds %.2fs' % (offset_s, MAX_OFFSET_S))
    if len(ev['mismatch_sections']) > MAX_MISMATCH_SECTIONS:
        failures.append('mismatch_sections=%d > %d' % (len(ev['mismatch_sections']), MAX_MISMATCH_SECTIONS))

    # Optional cross-check against full-chip 25.175 MHz Verilator audio
    if args.sim_wav and os.path.exists(args.sim_wav):
        with open(args.sim_wav, 'rb') as f:
            magic = f.read(4)
        if magic == b'RIFF':
            xc = ac.crosscheck_sim_wav(ours_wav, args.sim_wav)
            min_r = min(r for _, _, r in xc)
            mean_r = sum(r for _, _, r in xc) / len(xc)
            lags = [lag for _, lag, _ in xc]
            print('SIM_CROSSCHECK (%s): windows=%d min_r=%.5f mean_r=%.5f lags_samples=%s' % (
                args.sim_wav, len(xc), min_r, mean_r, lags
            ))
            if min_r < MIN_SIM_CORR:
                failures.append('sim_crosscheck min_r %.5f < %.2f' % (min_r, MIN_SIM_CORR))
        else:
            print('SIM_CROSSCHECK: skipped (WAV header incomplete in %s)' % args.sim_wav)

    # Optional visual & listening artifacts in full-WAV mode
    if full_wav_mode:
        spec_png = os.path.join(args.out_dir, 'spectrogram.png')
        ab_wav = os.path.join(args.out_dir, 'ab_compare.wav')
        ac.render_spectrogram_png(ours_wav, args.ref_wav, spec_png, tempo_ratio, offset_s)
        ab_dur = ac.write_ab_stereo_wav(bits, args.ref_wav, ab_wav, tempo_ratio, offset_s)
        print('ARTIFACTS: %s | %s (%.2fs stereo L=ours R=ref)' % (spec_png, ab_wav, ab_dur))

    if failures:
        print('AUDIO_TEST: FAIL (%s)' % ', '.join(failures))
        return 1
    print('AUDIO_TEST: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
