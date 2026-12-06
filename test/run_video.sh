#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p test/out .scratch/tmp
export TMPDIR="$ROOT_DIR/.scratch/tmp"

iverilog -g2005 -Wall -o .scratch/tmp/tb_video.vvp \
    src/project.v \
    src/player.v \
    src/freq_db.v \
    src/freq_db_2.v \
    src/phrase_db.v \
    src/phrase_db_2.v \
    src/phrase_id_db.v \
    src/vga_sync.v \
    src/video_core.v \
    src/video_rom.v \
    src/audio_synth.v \
    test/tb_video.v

vvp .scratch/tmp/tb_video.vvp
python3 test/render_and_compare.py
