#!/usr/bin/env bash
# Half-frame switch timing at the real 2098 song divider.
# Verilator runs the chip from reset through half-frame N (default 261, the
# whole song: about 25 minutes at 2 to 4 million cycles per second) and logs when
# each new half-frame starts on screen; test/timing/switch_model.py checks
# those against its exact clock-level model, which covers all 261 switches.
# Usage: bash test/timing/run.sh [N]   (N = 3 takes about 30 seconds)
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"
N="${1:-261}"
BUILD_DIR=.scratch/timing
mkdir -p "$BUILD_DIR"
/opt/homebrew/bin/verilator --cc --exe --build -j 8 -O3 -fno-case --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style --public-flat-rw --threads 1 \
    --top-module tt_um_pcider_bad_apple_vga -Mdir "$BUILD_DIR" -o timing_check \
    -CFLAGS "-std=c++17 -O3 -mcpu=native" -MAKEFLAGS "OPT_FAST=-O3 OPT_GLOBAL=-O3" \
    src/project.v src/player.v src/song_rom.v src/vga_sync.v src/video_core.v src/video_rom.v \
    test/timing/timing_main.cpp > "$BUILD_DIR/build.log" 2>&1 || { tail -30 "$BUILD_DIR/build.log"; exit 1; }
"$BUILD_DIR/timing_check" "$N" | tee "$BUILD_DIR/timing.log"
python3 test/timing/switch_model.py "$BUILD_DIR/timing.log"
