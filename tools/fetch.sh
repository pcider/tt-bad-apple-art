#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MEDIA_DIR="${SCRIPT_DIR}/media"
OUT_FILE="${MEDIA_DIR}/bad_apple.mp4"
URL="https://www.youtube.com/watch?v=FtutLA63Cp8"

mkdir -p "${MEDIA_DIR}"

if [ -f "${OUT_FILE}" ]; then
  echo "Already downloaded: ${OUT_FILE}"
  exit 0
fi

yt-dlp \
  --no-playlist \
  -f "bestvideo[ext=mp4]/best[ext=mp4]/bestvideo/best" \
  -o "${OUT_FILE}" \
  "${URL}"

echo "Downloaded: ${OUT_FILE}"
