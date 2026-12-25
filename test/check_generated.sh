#!/usr/bin/env bash
# Checks that every generated file in the repository comes out of its generator byte for byte:
#   src/song_rom.v                 tools/gen_song_rom.py from the TT03 tables in test/tt03_player_ref.v
#   src/video_rom.v and            tools/gen_video_rom.py --keyframes 175 from the 80x60
#   tools/video_params.json        source frames (downloaded once to its default --input, about 3.9 MB)
# Writes only to .scratch/ (git-ignored). Runs from any directory.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

OUT=".scratch/generated"
FRAMES=".scratch/exp/fetched/badapple80x60.bin"
FRAMES_URL="https://raw.githubusercontent.com/shadow1229/tt07-vga-player/481264182c259ee580716a434257b3fe9ea38955/bad_apple/badapple80x60.bin"
FRAMES_SHA256="732eceec9ec5d1053cb6213fc843e44408366eb751be548f3121d8d044d965d1"

mkdir -p "$OUT" "$(dirname "$FRAMES")"

if [ ! -f "$FRAMES" ]; then
    echo "Downloading the source frames from shadow1229/tt07-vga-player"
    curl -fsSL -o "$FRAMES.part" "$FRAMES_URL"
    mv "$FRAMES.part" "$FRAMES"
fi
if command -v sha256sum > /dev/null; then
    sum="$(sha256sum "$FRAMES" | cut -d' ' -f1)"
else
    sum="$(shasum -a 256 "$FRAMES" | cut -d' ' -f1)"
fi
if [ "$sum" != "$FRAMES_SHA256" ]; then
    echo "GENERATED: FAIL ($FRAMES has the wrong checksum)"
    exit 1
fi

python3 tools/gen_song_rom.py --out "$OUT/song_rom.v"
python3 tools/gen_video_rom.py --keyframes 175 --out-verilog "$OUT/video_rom.v" --out-json "$OUT/video_params.json"

fail=0
check() {
    if cmp -s "$1" "$2"; then
        echo "SAME    $2"
    else
        echo "DIFFERS $2"
        fail=1
    fi
}
check "$OUT/song_rom.v" src/song_rom.v
check "$OUT/video_rom.v" src/video_rom.v
check "$OUT/video_params.json" tools/video_params.json

if [ "$fail" -ne 0 ]; then
    echo "GENERATED: FAIL"
    exit 1
fi
echo "GENERATED: PASS"
