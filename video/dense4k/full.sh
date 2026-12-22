#!/bin/bash
# full dense 4K video: Metal4 panels of every chip (resumable), 44 checked segments, join, both audio versions, checks.
# Segments start once the layout is approved (file layout.ok).
cd "$(dirname "$0")"; PY=../../venv/bin/python; O=bad-apple-every-frame-a-chip-v3-dense-4k
for i in 1 2 3; do nice $PY m4fast.py 10 fast 0 6571 && break; echo "$(date +%T) metal pass $i stopped, resuming"; done
n=$(python3 -c "
import csv, os
s={r[\"shown\"] for r in csv.DictReader(open(\"../chips_final.csv\"))}; print(sum(not os.path.exists(\"fast/%05d.png\" % int(x)) for x in s))"); echo "$(date +%T) metal done, missing $n"; [ "$n" = 0 ] || { echo FULL_FAILED metal; exit 1; }
until [ -f layout.ok ]; do sleep 10; done
mkdir -p seg; export PY
seg() { a=$1; b=$((a + 149)); [ $b -gt 6571 ] && b=6571; o=seg/$(printf %05d $a).mp4; [ -f $o.ok ] && return 0
  nice $PY clip4k.py --frames $a $b --out $o > seg/$a.log 2>&1; n=$(ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=nb_read_packets -of csv=p=0 $o)
  if [ "$n" = $((b - a + 1)) ]; then touch $o.ok; echo "$(date +%T) seg $a ok"; else echo "$(date +%T) seg $a has $n frames"; fi; }
export -f seg; seq 0 150 6571 | xargs -P 5 -I{} bash -c "seg {}"
[ $(ls seg/*.ok | wc -l) = 44 ] || { echo FULL_FAILED segments; exit 1; }
ls seg/*.mp4 | sort | sed "s|^seg/|file |" > seg/l.txt; ffmpeg -y -v error -f concat -i seg/l.txt -c copy seg/v_all.mkv
for v in "chip:" "orig:-original-audio"; do ffmpeg -y -v error -i seg/v_all.mkv -i ../gh/audio_${v%%:*}.m4a -map 0:v -map 1:a -c copy -t 219.0667 -movflags +faststart $O${v#*:}.mp4; done
for f in $O.mp4 $O-original-audio.mp4; do echo "$f $(ffprobe -v error -count_packets -show_entries stream=codec_type,width,height,nb_read_packets -show_entries format=duration,size -of csv=p=0 $f | tr "\n" " ")"; done
echo "decode errors $(ffmpeg -v error -i $O-original-audio.mp4 -f null - 2>&1 | wc -l)"; echo "$(date +%T) FULL_DONE"
