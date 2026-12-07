#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"

# Optional first argument: a cut-timed schedule JSON.  Regenerate the ROM and
# params from it before simulating.
if [ $# -ge 1 ] && [ -n "${1:-}" ]; then
    python3 tools/gen_video_rom.py --schedule "$1" \
        --out-verilog src/video_rom.v --out-json tools/video_params.json
fi

python3 test/make_cases.py

iverilog -g2005 -Wall -o .scratch/tmp/tb_video.vvp \
    src/project.v \
    src/player.v \
    src/song_rom.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    test/tb_video.v

vvp .scratch/tmp/tb_video.vvp
python3 test/render_and_compare.py
