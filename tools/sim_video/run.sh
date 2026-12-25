#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

# Tools come from PATH; set VERILATOR or FFMPEG to use other copies
VERILATOR="${VERILATOR:-$(command -v verilator || echo /opt/homebrew/bin/verilator)}"
FFMPEG="${FFMPEG:-$(command -v ffmpeg || echo /opt/homebrew/bin/ffmpeg)}"
# -mcpu=native is the Arm spelling; x86 compilers want -march=native
case "$(uname -m)" in
    arm64|aarch64) NATIVE="-mcpu=native" ;;
    *) NATIVE="-march=native" ;;
esac
OUT_DIR=".scratch/sim"
BUILD_DIR="$OUT_DIR/build"
BIN="$BUILD_DIR/sim_vga"

mkdir -p "$BUILD_DIR"

echo "=== 1. Build Verilator simulator (--threads 1, -O3, -fno-case, LTO) ==="
"$VERILATOR" --cc --exe --build -j 8 \
    -O3 -fno-case --x-assign fast --x-initial fast -Wno-fatal --threads 1 \
    -CFLAGS "-std=c++17 -O3 $NATIVE -flto" \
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
    tools/sim_video/sim_main.cpp

echo "=== 2. Simulate full 220.07 s (219.07 s song + 1 s) at 60 fps + 48 kHz WAV ==="
VIDEO_CMD="$FFMPEG -y -loglevel error -f rawvideo -pix_fmt rgb24 -s 640x480 -framerate 5035/84 -i - -c:v libx264 -pix_fmt yuv420p -crf 23 -preset fast $OUT_DIR/video_only.mp4"

"$BIN" \
    --seconds 220.07 \
    --frame-stride 1 \
    --video-cmd "$VIDEO_CMD" \
    --wav "$OUT_DIR/bad_apple_audio.wav" \
    --dump-frame "14:$OUT_DIR/check_014s.rgb" \
    --dump-frame "60:$OUT_DIR/check_060s.rgb" \
    --dump-frame "121:$OUT_DIR/check_121s.rgb" \
    --dump-frame "218:$OUT_DIR/check_218s.rgb"

echo "=== 3. Mux H.264 video + AAC audio into MP4 ==="
"$FFMPEG" -y -loglevel error \
    -i "$OUT_DIR/video_only.mp4" \
    -i "$OUT_DIR/bad_apple_audio.wav" \
    -c:v copy \
    -c:a aac -b:a 128k \
    -movflags +faststart \
    "$OUT_DIR/bad_apple_sim.mp4"

echo "=== 4. Create 10 s preview clip (60 s to 70 s) ==="
"$FFMPEG" -y -loglevel error \
    -ss 60 -t 10 \
    -i "$OUT_DIR/bad_apple_sim.mp4" \
    -c:v libx264 -pix_fmt yuv420p -crf 23 -preset fast \
    -c:a aac -b:a 128k \
    -movflags +faststart \
    "$OUT_DIR/preview_10s.mp4"

echo "=== 5. Create 24-frame contact sheet PNG (6x4 grid) ==="
"$FFMPEG" -y -loglevel error \
    -i "$OUT_DIR/bad_apple_sim.mp4" \
    -vf "fps=24/220.05,scale=320:240,tile=6x4" \
    -frames:v 1 \
    "$OUT_DIR/contact_sheet.png"

echo "=== 6. Verify 4 sampled frames pixel-exact and check A/V lengths ==="
python3 tools/sim_video/verify.py \
    --check-frame "14:$OUT_DIR/check_014s.rgb" \
    --check-frame "60:$OUT_DIR/check_060s.rgb" \
    --check-frame "121:$OUT_DIR/check_121s.rgb" \
    --check-frame "218:$OUT_DIR/check_218s.rgb" \
    --media "$OUT_DIR/bad_apple_sim.mp4" \
    --wav "$OUT_DIR/bad_apple_audio.wav" \
    --preview "$OUT_DIR/preview_10s.mp4"

echo "=== 7. Pause test (ui[0]=1 for 2 s at t=14 s, then 2 s resume) ==="
"$BIN" --quiet --pause-test 14.0 2.0 2.0

echo "=== 8. Output files ==="
ls -lh \
    "$OUT_DIR/bad_apple_sim.mp4" \
    "$OUT_DIR/preview_10s.mp4" \
    "$OUT_DIR/contact_sheet.png" \
    "$OUT_DIR/bad_apple_audio.wav"
