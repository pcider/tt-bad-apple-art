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

        # The dumped VGA frame is one of the frames just after `sec`; each shows the picture index the
        # vy 522 latch took (regular keyframe or hero insert), see gen_video_rom.kf_index_for_ticks.
        n0 = int(sec * F_CLK) // 420000
        cands = []
        for n in range(n0, n0 + 4):
            k = gen_video_rom.kf_index_for_ticks(params, (420000 * n - 2400) // SONG_DIV)
            if k not in cands:
                cands.append(k)
        best = None
        for kf_idx in cands:
            ref_rows = gen_video_rom.render_vga_frame_from_params(params, kf_idx)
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
            if best is None or mismatches < best[1]:
                best = (kf_idx, mismatches, rgb_err)
        kf_idx, mismatches, rgb_err = best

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
