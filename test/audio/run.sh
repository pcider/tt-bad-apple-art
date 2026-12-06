#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

EXTRA_ARGS=()
if [ "${1:-}" = "--full" ]; then
    shift
    if [ -f ".scratch/ref/tt03-bad-apple.wav" ]; then
        EXTRA_ARGS+=(--ref-wav ".scratch/ref/tt03-bad-apple.wav")
    fi
    if [ -f ".scratch/sim/bad_apple_audio.wav" ]; then
        EXTRA_ARGS+=(--sim-wav ".scratch/sim/bad_apple_audio.wav")
    fi
fi

python3 test/audio/test_audio.py ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"} "$@"
