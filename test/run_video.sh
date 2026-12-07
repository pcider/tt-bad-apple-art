#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"

iverilog -g2005 -Wall -o .scratch/tmp/tb_video.vvp \
    src/project.v \
    src/player.v \
    src/song_rom.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    src/audio_synth.v \
    test/tb_video.v

vvp .scratch/tmp/tb_video.vvp | tee test/out/tb_video.log
grep -q 'TB_VIDEO: DONE' test/out/tb_video.log
# Compare hard frames at ui[1]=0 and both dither phases at ui[1]=1.
python3 test/render_and_compare.py
python3 tools/gen_transform.py check
