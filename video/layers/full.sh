#!/bin/bash
# full every-layer video: 66 checked segments of 100 frames (resumable), join, original song, checks
# usage: full.sh (1080p) | SCALE=2 full.sh (4K). JOBS = segments at once
cd "$(dirname "$0")"; export PY=../../venv/bin/python SCALE=${SCALE:-1}; T=1080p; [ $SCALE = 2 ] && { T=4k; export PRESET=${PRESET:-fast} CRF=${CRF:-20}; }
O=bad-apple-every-frame-a-chip-all-layers-$T.mp4; mkdir -p seg
seg() { a=$1; b=$((a + 99)); [ $b -gt 6571 ] && b=6571; o=seg/$(printf %05d $a).mp4; [ -f $o.ok ] && return 0
  nice $PY layers.py --frames $a $b --out $o > seg/$a.log 2>&1; n=$(ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=nb_read_packets -of csv=p=0 $o)
  if [ "$n" = $((b - a + 1)) ]; then touch $o.ok; echo "$(date +%T) seg $a ok"; else echo "$(date +%T) seg $a has $n frames"; fi; }
export -f seg; echo "$(date +%T) start"; for i in 1 2; do seq 0 100 6571 | xargs -P ${JOBS:-10} -I{} bash -c "seg {}"; done
[ $(ls seg/*.ok | wc -l) = 66 ] || { echo FULL_FAILED segments; exit 1; }
ls seg/*.mp4 | sort | sed "s|^seg/|file |" > seg/l.txt; ffmpeg -y -v error -f concat -i seg/l.txt -c copy seg/v_all.mkv
ffmpeg -y -v error -i seg/v_all.mkv -i ../gh/audio_orig.m4a -map 0:v -map 1:a -c copy -t 219.0667 -movflags +faststart $O && rm seg/v_all.mkv
echo "$O $(ffprobe -v error -count_packets -show_entries stream=codec_type,width,height,nb_read_packets -show_entries format=duration,size -of csv=p=0 $O | tr "\n" " ")"
echo "decode errors $(ffmpeg -v error -i $O -f null - 2>&1 | wc -l)"; echo "$(date +%T) FULL_DONE"
