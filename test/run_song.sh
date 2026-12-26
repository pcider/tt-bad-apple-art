#!/usr/bin/env bash
# Song equivalence against the verbatim TT03 player (test/tt03_player_ref.v).
#   compare : the whole chip next to TT03 for 300,000 song ticks, then 2,500 ticks
#             with the real 25.175 MHz / 2098 divider (test/compare_tb.v)
#   loop    : src/player.v next to TT03 over two whole song loops, about
#             9.5 million ticks, including the song_wrap pulse (test/song_loop_tb.v)
# Usage: test/run_song.sh [compare|loop|all]   (default all; runs from any directory)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

TMP_DIR=".scratch/tmp"
mkdir -p "$TMP_DIR"

run_tb() {
    local name="$1" tag="$2"
    shift 2
    iverilog -g2005 -o "$TMP_DIR/$name.vvp" "$@"
    vvp -n "$TMP_DIR/$name.vvp" > "$TMP_DIR/$name.log"
    grep "$tag" "$TMP_DIR/$name.log"
    grep -q "$tag: PASS" "$TMP_DIR/$name.log"
}

what="${1:-all}"

if [ "$what" = "compare" ] || [ "$what" = "all" ]; then
    run_tb compare_tb COMPARE \
        test/compare_tb.v \
        src/project.v \
        src/player.v \
        src/song_rom.v \
        src/vga_sync.v \
        src/video_core.v \
        src/video_rom.v
fi

if [ "$what" = "loop" ] || [ "$what" = "all" ]; then
    run_tb song_loop_tb SONG_LOOP \
        test/song_loop_tb.v \
        src/player.v \
        src/song_rom.v
fi
