#!/usr/bin/env bash
# Pixel-exact video test: test/tb_video.v captures whole 640x480 frames from the
# uo_out pins at five song times, and test/render_and_compare.py checks them
# against the reference renderer in tools/gen_video_rom.py. Runs from any directory.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"

# The design files have no `timescale (they need none), so silence that warning
iverilog -g2005 -Wall -Wno-timescale -o .scratch/tmp/tb_video.vvp \
    src/project.v \
    src/player.v \
    src/song_rom.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    test/tb_video.v

vvp -n .scratch/tmp/tb_video.vvp | tee .scratch/tmp/tb_video.log
grep -q 'TB_VIDEO: DONE' .scratch/tmp/tb_video.log
python3 test/render_and_compare.py
