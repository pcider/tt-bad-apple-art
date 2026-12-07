#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"

# Optional --regen rebuilds the committed ROMs from best.npz first.
if [ "${1:-}" = "--regen" ]; then
    python3 tools/gen_seg_rom.py
fi

python3 test/make_cases.py

iverilog -g2005 -Wall -o .scratch/tmp/tb_video.vvp \
    src/project.v \
    src/player.v \
    src/song_rom.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    src/schedule_rom.v \
    test/tb_video.v

vvp .scratch/tmp/tb_video.vvp
python3 test/render_and_compare.py
