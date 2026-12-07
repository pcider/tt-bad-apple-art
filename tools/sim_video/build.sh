#!/usr/bin/env bash
# Builds the Verilator simulator into .scratch/sim/build/sim_vga (sources as in info.yaml)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

VERILATOR="/opt/homebrew/bin/verilator"
BUILD_DIR=".scratch/sim/build"

mkdir -p "$BUILD_DIR"

"$VERILATOR" --cc --exe --build -j 8 \
    -O3 -fno-case --x-assign fast --x-initial fast -Wno-fatal --threads 1 \
    -CFLAGS "-std=c++17 -O3 -mcpu=native -flto" \
    -LDFLAGS "-flto" \
    -MAKEFLAGS "OPT_FAST=-O3 OPT_GLOBAL=-O3" \
    --top-module tt_um_pcider_bad_apple_vga \
    -Mdir "$BUILD_DIR" \
    -o sim_vga \
    src/project.v \
    src/player.v \
    src/song_rom.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    src/video_dur.v \
    src/audio_synth.v \
    tools/sim_video/sim_main.cpp
