#!/usr/bin/env python3
import argparse
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import audio_common as ac


def main():
    ap = argparse.ArgumentParser(description='Extract compact reference note list from WAV')
    ap.add_argument(
        '--wav',
        default=os.path.join(SCRIPT_DIR, '..', '..', '.scratch', 'ref', 'tt03-bad-apple.wav'),
        help='Reference WAV path',
    )
    ap.add_argument(
        '--out',
        default=os.path.join(SCRIPT_DIR, 'tt03_reference_notes.json'),
        help='Output JSON path',
    )
    args = ap.parse_args()

    sr, dur_s, midi_track, _ = ac.track_pitch_wav(args.wav)
    notes = ac.extract_notes(midi_track)
    midis = sorted(set(n['midi'] for n in notes))

    payload = {
        'source': os.path.basename(args.wav),
        'sample_rate': sr,
        'duration_s': round(dur_s, 6),
        'hop_s': ac.HOP_S,
        'win_s': ac.WIN_S,
        'note_count': len(notes),
        'midi_min': midis[0] if midis else 0,
        'midi_max': midis[-1] if midis else 0,
        'notes': [[n['start'], n['dur'], n['midi']] for n in notes],
    }

    with open(args.out, 'w') as f:
        json.dump(payload, f, separators=(',', ':'))
        f.write('\n')

    sz = os.path.getsize(args.out)
    print('EXTRACTED: notes=%d dur=%.3fs midi=%d..%d size=%d bytes -> %s' % (
        len(notes), dur_s, payload['midi_min'], payload['midi_max'], sz, args.out
    ))
    return 0


if __name__ == '__main__':
    sys.exit(main())
