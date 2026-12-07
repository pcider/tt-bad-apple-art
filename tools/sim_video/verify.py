#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gen_transform

WIDTH = 640
HEIGHT = 480
F_CLK = 25175000
SONG_DIV = 2098


def check_frames(frame_specs, ui_in):
    cfg, q = gen_transform.load_variant()
    bs = gen_transform.Basis(cfg)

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

        # The dumped picture is latched in the vertical blank 1 to 2 VGA frames after the
        # requested time, so take the frame index there; pick times away from frame steps
        song_ticks = int((sec + 0.025) * F_CLK // SONG_DIV)
        fr = gen_transform.frame_at_ticks(cfg, song_ticks)
        if gen_transform.frame_at_ticks(cfg, int((sec + 0.04) * F_CLK // SONG_DIV)) != \
                gen_transform.frame_at_ticks(cfg, int(sec * F_CLK // SONG_DIV)):
            print('PIXEL_CHECK t=%.3fs is too close to a frame step; choose another time' % sec)
            return False
        field, _, _ = gen_transform.recon_frame(cfg, q, fr, bs)
        dither = bool(ui_in & 2)
        refs = [gen_transform.render_vga(cfg, field, not dither, odd) for odd in range(1 + dither)]

        best_mismatches = None
        rgb_err = 0
        for parity, ref_rows in enumerate(refs):
            mm = 0
            re = 0
            for y in range(HEIGHT):
                rr = ref_rows[y]
                row_off = y * WIDTH * 3
                for x in range(WIDTH):
                    idx = row_off + x * 3
                    r = raw[idx]
                    g = raw[idx + 1]
                    b = raw[idx + 2]
                    if parity == 0 and (r != g or g != b):
                        re += 1
                    if r != rr[x]:
                        mm += 1
            if parity == 0:
                rgb_err = re
            if best_mismatches is None or mm < best_mismatches:
                best_mismatches = mm
        mismatches = best_mismatches

        total_mismatches += mismatches
        total_rgb_err += rgb_err
        total_pixels += WIDTH * HEIGHT
        print('PIXEL_CHECK t=%.3fs variant=%s frame=%d mismatches=%d rgb_err=%d path=%s' % (
            sec, cfg['name'], fr, mismatches, rgb_err, path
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


def check_media(mp4_path, wav_path, preview_path, min_dur=219.0, preview_dur=10.0):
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
    if v_dur < min_dur or a_dur < min_dur or diff_s > 0.25:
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
        if abs(p_dur - preview_dur) > 0.5:
            ok = False

    print('MEDIA_CHECK_RESULT: %s' % ('PASS' if ok else 'FAIL'))
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-frame', action='append', default=[])
    parser.add_argument('--ui-in', type=lambda v: int(v, 0), default=0, help='ui_in value used by the simulator')
    parser.add_argument('--media', default='')
    parser.add_argument('--wav', default='')
    parser.add_argument('--preview', default='')
    parser.add_argument('--min-duration', type=float, default=219.0)
    parser.add_argument('--preview-duration', type=float, default=10.0)
    args = parser.parse_args()

    ok = True
    if args.check_frame:
        ok = check_frames(args.check_frame, args.ui_in) and ok
    if args.media:
        ok = check_media(args.media, args.wav, args.preview, args.min_duration, args.preview_duration) and ok
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
