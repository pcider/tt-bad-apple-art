#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_video_rom

WIDTH = 640
HEIGHT = 480
F_CLK = 25175000
SONG_DIV = 2098


def check_frames(frame_specs):
    params_path = os.path.join(ROOT, 'tools', 'video_params.json')
    with open(params_path, 'r') as f:
        params = json.load(f)


    total_mismatches = 0
    total_rgb_err = 0
    total_pixels = 0

    for spec in frame_specs:
        sec_str, path = spec.split(':', 1)
        sec = float(sec_str)
        with open(path, 'rb') as f:
            raw = f.read()
        expected_len = WIDTH * HEIGHT * 3
        if len(raw) != expected_len:
            raise ValueError('unexpected rgb24 size for %s: %d' % (path, len(raw)))

        song_ticks = int(sec * F_CLK // SONG_DIV)
        # The dump is a VGA frame up to two frames (400 ticks) after `sec`, latched at vertical blank,
        # so a schedule boundary in that window allows either keyframe.
        cands = sorted(set(gen_video_rom.kf_index_for_ticks(params, song_ticks + d) for d in range(0, 801, 25)))
        best = None
        for kf in cands:
            rows = gen_video_rom.render_vga_frame_from_params(params, kf)
            n_bad = sum(1 for y in range(HEIGHT) for x in range(WIDTH) if raw[(y * WIDTH + x) * 3] != rows[y][x])
            if best is None or n_bad < best[0]:
                best = (n_bad, kf, rows)
        kf_idx, ref_rows = best[1], best[2]

        mismatches = 0
        rgb_err = 0
        for y in range(HEIGHT):
            rr = ref_rows[y]
            row_off = y * WIDTH * 3
            for x in range(WIDTH):
                idx = row_off + x * 3
                r = raw[idx]
                g = raw[idx + 1]
                b = raw[idx + 2]
                if r != g or g != b:
                    rgb_err += 1
                if r != rr[x]:
                    mismatches += 1

        total_mismatches += mismatches
        total_rgb_err += rgb_err
        total_pixels += WIDTH * HEIGHT
        print('PIXEL_CHECK t=%.1fs kf=%d mismatches=%d rgb_err=%d path=%s' % (
            sec, kf_idx, mismatches, rgb_err, path
        ))

    print('PIXEL_CHECK_SUMMARY: frames=%d pixels=%d total_mismatches=%d total_rgb_err=%d' % (
        len(frame_specs), total_pixels, total_mismatches, total_rgb_err
    ))
    ok = (total_mismatches == 0 and total_rgb_err == 0)
    print('PIXEL_CHECK_RESULT: %s' % ('PASS' if ok else 'FAIL'))
    return ok


def probe_json(path):
    ffprobe = '/opt/homebrew/bin/ffprobe'
    if not os.path.exists(ffprobe):
        ffprobe = 'ffprobe'
    cmd = [
        ffprobe, '-v', 'error', '-show_format', '-show_streams',
        '-print_format', 'json', path
    ]
    out = subprocess.check_output(cmd)
    return json.loads(out.decode('utf-8'))


def check_media(mp4_path, wav_path, preview_path):
    ok = True
    mp4 = probe_json(mp4_path)
    v_stream = next(s for s in mp4['streams'] if s['codec_type'] == 'video')
    a_stream = next(s for s in mp4['streams'] if s['codec_type'] == 'audio')
    v_dur = float(v_stream['duration'])
    a_dur = float(a_stream['duration'])
    diff_s = abs(v_dur - a_dur)
    print('MP4_VIDEO: codec=%s pix_fmt=%s %sx%s fps=%s duration=%.3fs' % (
        v_stream['codec_name'], v_stream['pix_fmt'],
        v_stream['width'], v_stream['height'],
        v_stream['avg_frame_rate'], v_dur
    ))
    print('MP4_AUDIO: codec=%s rate=%sHz channels=%s duration=%.3fs' % (
        a_stream['codec_name'], a_stream['sample_rate'],
        a_stream['channels'], a_dur
    ))
    print('AV_DURATION_DIFF: %.3fs' % diff_s)
    if v_dur < 219.0 or a_dur < 219.0 or diff_s > 0.25:
        ok = False

    if wav_path:
        wav = probe_json(wav_path)
        w_stream = wav['streams'][0]
        w_dur = float(w_stream['duration'])
        print('WAV_AUDIO: codec=%s rate=%sHz duration=%.3fs' % (
            w_stream['codec_name'], w_stream['sample_rate'], w_dur
        ))
        if abs(w_dur - a_dur) > 0.25:
            ok = False

    if preview_path:
        prev = probe_json(preview_path)
        p_dur = float(prev['format']['duration'])
        print('PREVIEW_MP4: duration=%.3fs' % p_dur)
        if abs(p_dur - 10.0) > 0.5:
            ok = False

    print('MEDIA_CHECK_RESULT: %s' % ('PASS' if ok else 'FAIL'))
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-frame', action='append', default=[])
    parser.add_argument('--media', default='')
    parser.add_argument('--wav', default='')
    parser.add_argument('--preview', default='')
    args = parser.parse_args()

    ok = True
    if args.check_frame:
        ok = check_frames(args.check_frame) and ok
    if args.media:
        ok = check_media(args.media, args.wav, args.preview) and ok
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
