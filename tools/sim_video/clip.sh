#!/usr/bin/env bash
# Renders a clip of the song from the Verilator model with sound and checks three frames
# pixel for pixel. The model always starts at reset, so it simulates 0 .. START+LEN s.
# usage: bash tools/sim_video/clip.sh [START_S] [LEN_S] [OUT_DIR]   (default 55 25 .scratch/transform)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

START=${1:-55}
LEN=${2:-25}
OUT_DIR=${3:-.scratch/transform}
FFMPEG="/opt/homebrew/bin/ffmpeg"
BIN=".scratch/sim/build/sim_vga"
VARIANT=$(python3 -c "import json; print(json.load(open('tools/transform/active.json'))['variant'])")
END=$(python3 -c "print($START + $LEN + 0.1)")
NAME="bad_apple_${VARIANT}_${START}s_${LEN}s"
TMP="$OUT_DIR/tmp"

mkdir -p "$TMP"

echo "=== 1. Build Verilator simulator ==="
bash tools/sim_video/build.sh > "$TMP/build.log"

# Three check times in the middle of a stored frame, spread over the clip
read -r C1 C2 C3 < <(python3 - "$START" "$LEN" <<'PY'
import json, sys
sys.path.insert(0, 'tools')
import gen_transform as g
cfg, _ = g.load_variant()
start, length = float(sys.argv[1]), float(sys.argv[2])
out = []
for k in (0.15, 0.5, 0.85):
    t = start + k * length
    fr = g.frame_at_ticks(cfg, int(t * 25175000 // 2098))
    t0, t1 = g.frame_span_ticks(cfg, fr)
    out.append('%.4f' % (0.5 * (t0 + t1) * 2098 / 25175000.0))
print(' '.join(out))
PY
)

echo "=== 2. Simulate 0 .. $END s (variant $VARIANT), 30 fps video + 48 kHz WAV ==="
VIDEO_CMD="$FFMPEG -y -loglevel error -f rawvideo -pix_fmt rgb24 -s 640x480 -framerate 5035/168 -i - -c:v libx264 -pix_fmt yuv420p -crf 18 -preset fast $TMP/video_only.mp4"
"$BIN" \
    --seconds "$END" \
    --frame-stride 2 \
    --video-cmd "$VIDEO_CMD" \
    --wav "$TMP/audio.wav" \
    --dump-frame "$C1:$TMP/check_1.rgb" \
    --dump-frame "$C2:$TMP/check_2.rgb" \
    --dump-frame "$C3:$TMP/check_3.rgb"

echo "=== 3. Cut $START s + $LEN s and mux AAC audio ==="
"$FFMPEG" -y -loglevel error \
    -ss "$START" -t "$LEN" -i "$TMP/video_only.mp4" \
    -ss "$START" -t "$LEN" -i "$TMP/audio.wav" \
    -c:v libx264 -pix_fmt yuv420p -crf 18 -preset fast \
    -c:a aac -b:a 128k \
    -movflags +faststart \
    "$OUT_DIR/$NAME.mp4"

echo "=== 4. Check frames at $C1 $C2 $C3 s and the clip ==="
python3 tools/sim_video/verify.py \
    --check-frame "$C1:$TMP/check_1.rgb" \
    --check-frame "$C2:$TMP/check_2.rgb" \
    --check-frame "$C3:$TMP/check_3.rgb" \
    --media "$OUT_DIR/$NAME.mp4" \
    --min-duration "$(python3 -c "print($LEN - 0.2)")"

ls -lh "$OUT_DIR/$NAME.mp4"
