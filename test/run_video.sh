#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"
rm -f test/out/*.raw test/out/manifest.txt

iverilog -g2005 -Wall -o .scratch/tmp/tb_video.vvp \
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
