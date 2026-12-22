#!/usr/bin/env bash
# Every frame a signed-off chip: one range of video frames, inside ghcr.io/librelane/librelane:3.0.14 (amd64 or arm64).
# usage: run_frames.sh <first> <last> <in_dir> <out_dir>
#   in_dir  = the job bundle (read only); out_dir gets one fNNNNN/ per frame, failed.txt, not_started.txt, run.log
#   env: THREADS (4), BUDGET_MIN (300: no new frame starts after this), PYDEPS (dir for the pinned wheels, default /tmp/sv2py)
# Per frame: D placement (cold on the first frame of the range, then warm from the previous frame) -> detailed route with
# a watchdog, ECO rounds if a few violations are left -> picture fill + LibreLane finish -> Metal4 picture reroute + art
# -> sign-off of the final tile (Magic DRC, Netgen LVS, KLayout full deck + antenna, connectivity, STA tt/ss) -> renders.
# Frames whose picture equals the previous frame's get fNNNNN/same_as.txt instead of a new chip. Re-running resumes.
set -u; A=$1; Z=$2; IN=$(cd "$3" && pwd); mkdir -p "$4"; OUT=$(cd "$4" && pwd); J=$(cd "$(dirname "$0")" && pwd)
T=${THREADS:-4}; BUDGET=$(( ${BUDGET_MIN:-300} * 60 )); T0=$(date +%s); TOP=tt_um_pcider_bad_apple_vga
say() { echo "$(date +%T) $*" | tee -a $OUT/run.log; }
# work tree: a writable copy of the code, fixed paths /w (design tree) and /pdk, /build (as on the node)
W=/tmp/sv2w; rm -rf $W; mkdir -p $W /pdk /build $OUT/.work; cp -r $IN/v1 $W/; ln -sfn $W/v1/v2 /w; ln -sfn $W/v1/v2 /work
ln -sfn $IN/pdk/gf180mcuD /pdk/gf180mcuD; ln -sfn $IN/pdk/gf180mcuD/libs.ref /pdk/libs.ref; ln -sfn $IN/pdk/gf180mcuD/libs.tech /pdk/libs.tech; ln -sfn $IN/builds/k175/runs /build/runs
mkdir -p $W/v1/v2/route $W/v1/v2/place2/m; ln -sfn $OUT/.work $W/v1/v2/route/runs
python3 $J/fix_bundle.py $W/v1/v2 || exit 1
# Python packages not in the image (pinned, see requirements.txt), from the image's bundled pip
PD=${PYDEPS:-/tmp/sv2py}; LDP=$(dirname "$(ls /nix/store/*-gcc-*-lib/lib/libstdc++.so.6 | head -1)"):$(dirname "$(ls /nix/store/*-zlib-*/lib/libz.so.1 | head -1)")
py() { LD_LIBRARY_PATH=$LDP PYTHONPATH=$PD OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 NUMBA_CACHE_DIR=/tmp/numba python3 "$@"; }
py -c "import numpy, cv2, numba" 2> /dev/null || { PIP=$(ls /nix/store/*-python3-3.13*-env/lib/python3.13/ensurepip/_bundled/pip-*.whl | head -1)
  python3 $PIP/pip install -q --root-user-action ignore --target $PD -r $J/requirements.txt > $OUT/pip.log 2>&1 && py -c "import numpy, cv2, numba" || { say "PYDEPS_FAIL"; exit 1; }; }
# the annealer: compiled here with plain IEEE arithmetic (same placements on x86 and ARM)
GCC=$(ls -d /nix/store/*-gcc-wrapper-* | head -1)/bin/gcc; SA=/tmp/sa2; $GCC -O2 -ffp-contract=off -o $SA $J/sa.c -lm || { say "SA_BUILD_FAIL"; exit 1; }
export SV_MASKS=$IN/masks SV_BUILDS=$IN/builds SV_PDK=$IN/pdk/gf180mcuD SV_CANVAS=k175
cd $W/v1/v2; rep() { local l; l=$(grep -m1 "^$1," $IN/masks/index.csv) || return 0; l=${l#*,}; echo "${l%%,*}"; }   # no awk in the image

place() {  # place <frame> <lambda> <previous .sites or -> <out prefix>
  local s; s=$(printf %05d "$1"); [ -f place2/m/black_$s.f32 ] || py place2/maps.py "$1" > /dev/null || return 1
  if [ "$3" = - ]; then $SA place2/net.txt - place2/m/black_$s.f32 $4.sites "$2" 8 0.2 25 1 1 -100 > $4.sa.log 2>&1
  else $SA place2/net.txt "$3" place2/m/black_$s.f32 $4.sites "$2" 2 0.2 12 "$1" 1 -100 0 99 99 99 6 > $4.sa.log 2>&1; fi && py place2/topos.py $4.sites $4.pos; }

route() {  # route <run dir> <pos>  -> <run dir>/routed.{odb,def} with 0 violations, or return 1
  local O=$1 k IN_ D_ l=; rm -rf $O/r; mkdir -p $O/r
  OUT=/w/$O/r THREADS=$T DRC_STEP=0 POS=/w/$2 openroad -exit -no_splash /w/route/scratch.tcl > $O/r/log 2>&1 & local pid=$!
  py $J/watchlog.py $O/r/log $pid $O/r/trajectory.txt 3600; local rc=$?; wait $pid 2> /dev/null
  [ $rc = 0 ] && grep -q SCRATCH_DONE $O/r/log || { echo "stopped ($(tail -1 $O/r/trajectory.txt | cut -c1-80))"; return 1; }
  IN_=$O/r/routed.odb; D_=$O/r/polish.drc; [ -s $D_ ] || D_=$O/r/main.drc
  if grep -q "LEFT_AFTER_MAIN 0" $O/r/log || ! grep -q "violation type" $D_; then cp $O/r/routed.odb $O/r/routed.def $O/; echo "clean, 0 ECO"; return 0; fi
  for k in 1 2 3; do mkdir -p $O/r/e$k
    IN=/w/$IN_ DRC=/w/$D_ OUT=/w/$O/r/e$k THREADS=$T timeout 3600 openroad -exit -no_splash /w/place2/eco2.tcl > $O/r/e$k/log 2>&1
    l=$(grep -o "ECO_LEFT [0-9]*" $O/r/e$k/log | cut -d' ' -f2)
    [ "$l" = 0 ] && { cp $O/r/e$k/routed.odb $O/r/e$k/routed.def $O/; echo "clean, $k ECO"; return 0; }
    [ -s $O/r/e$k/eco.drc ] || break; IN_=$O/r/e$k/routed.odb; D_=$O/r/e$k/eco.drc; done
  echo "ECO left ${l:-?}"; return 1; }

post() {  # post <frame> <run dir>: fill, LibreLane finish, Metal4 picture, sign-off, renders, result dir
  local f=$1 O=$2 p K RD M t0; p=$(printf %05d $f); K=$OUT/f$p; RD=$O/d/src/runs/so; M=$O/m4; t0=$(date +%s)
  t() { echo "$1 $(( $(date +%s) - t0 ))" >> $O/times.txt; t0=$(date +%s); }
  py route/fillplan.py $O/routed.def $f $O/plan > $O/so.log 2>&1 && OUT=/w/$O openroad -exit -no_splash /w/route/fill.tcl >> $O/so.log 2>&1 || return 1
  rm -rf $O/d; cp -r route/design $O/d; cp $O/filled.odb $O/filled.def $O/d/in/
  echo "{\"odb\": \"/w/$O/d/in/filled.odb\", \"def\": \"/w/$O/d/in/filled.def\", \"nl\": \"/w/$O/d/in/$TOP.nl.v\", \"pnl\": \"/w/$O/d/in/$TOP.pnl.v\", \"sdc\": \"/w/$O/d/in/$TOP.sdc\", \"metrics\": {}}" > $O/d/in/state.json
  (cd $O/d && librelane --manual-pdk --pdk-root $IN/pdk --pdk gf180mcuD --run-tag so --from OpenROAD.FillInsertion --with-initial-state in/state.json src/config_merged.json) >> $O/so.log 2>&1
  cp $RD/final/gds/$TOP.gds $O/final.gds && cp $RD/final/metrics.csv $O/so_metrics.csv || return 1; t finish
  mkdir -p $M/sta $M/lvs $O/m4cache
  SV_CANVAS=dir:$PWD/$O py -u gen_frames_v2.py --frames $f --out $M > $M/gen.log 2>&1 && SV_CANVAS=dir:$PWD/$O py -c "import gen_frames_v2 as G;G.write_full('$M/m4/f${p}_m4.gds','$M/full.gds')" || return 1; t picture
  ( export SV_CANVAS=dir:$PWD/$O; py checks/check_conn_v2.py $M/full.gds > $M/conn.csv 2> $M/conn.err
    export GDS=/w/$M/full.gds PNL=/w/$RD/final/pnl/$TOP.pnl.v OUTDIR=/w/$M/lvs PDK_ROOT=/pdk PDK=gf180mcuD; MG="magic -dnull -noconsole -rcfile /pdk/gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
    $MG /w/m4d/drc.tcl > $M/lvs/drc.log 2>&1; $MG /w/m4d/extract.tcl > $M/lvs/magic.log 2>&1; netgen -batch source /w/m4d/lvs.tcl > $M/lvs/lvs.log 2>&1
    py sta/make_def.py $M/routes/f$p.pkl $M/sta/m4.def > $M/sta/def.log 2>&1; cp $RD/final/def/$TOP.def $M/sta/chip.def
    for x in chip m4; do DEF=/w/$M/sta/$x.def openroad -exit -no_splash /w/node/sta_k175.tcl > $M/sta/$x.sta.log 2>&1; done
    py render/render_v2.py static > $M/render.log 2>&1; py render/render_v2.py delayer $M/full.gds $M/si.png 2048 >> $M/render.log 2>&1
    (cd render && py render_clip.py ../$M ../$M/metal $f >> ../$M/render.log 2>&1) ) & local side=$!
  for x in "full all,-antenna" "ant antenna"; do set -- $x
    PATH=/w/checks:$PATH klayout -b -r $IN/pdk_deck/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc -rd input=/w/$M/full.gds -rd topcell=$TOP -rd variant=gf180mcuD \
      -rd run_mode=deep -rd threads=1 -rd decks="$2" -rd report=/w/$M/full.$1.xml > $M/full.$1.log 2>&1; done
  wait $side; t signoff_renders
  py $J/row.py $f $O > $O/row.out 2>&1 || return 1
  rm -rf $K.tmp; mkdir -p $K.tmp/logs; cp $O/row.json $K.tmp/; cp $O/signoff.json $K.tmp/; cp $M/si.png $K.tmp/delayered.png; cp $M/metal/full_$p.png $K.tmp/metal.png
  gzip -c $M/full.gds > $K.tmp/final.gds.gz; gzip -c $O/routed.odb > $K.tmp/routed.odb.gz; cp $O/plan.pos $K.tmp/placement.pos
  cp $O/times.txt $O/r/trajectory.txt $M/gen_results.csv $M/conn.csv $O/so_metrics.csv $M/lvs/drc.log $M/sta/*.sta.log $M/full.full.xml $M/full.ant.xml $K.tmp/logs/; gzip -c $M/lvs/lvs.rpt > $K.tmp/logs/lvs.rpt.gz
  grep -q '"pass": true' $O/row.json || echo "sign-off: $(cat $O/row.txt)" > $K.tmp/FAILED
  rm -rf $K; mv $K.tmp $K; rm -rf $O; }

prev=-; say "range $A-$Z start (threads $T, budget $((BUDGET / 60)) min, $(uname -m))"; : > $OUT/not_started.txt
for f in $(seq $A $Z); do p=$(printf %05d $f); K=$OUT/f$p; O=route/runs/F$p
  [ -f $K/row.json ] || [ -f $K/same_as.txt ] || [ -f $K/FAILED ] && { [ -f $OUT/.work/sites_$p ] && prev=$OUT/.work/sites_$p; continue; }
  r=$(rep $f); if [ -n "$r" ] && [ "$r" != "$f" ] && [ "$r" -ge $A ]; then mkdir -p $K; echo $r > $K/same_as.txt; continue; fi
  [ $(( $(date +%s) - T0 )) -gt $BUDGET ] && { echo $f >> $OUT/not_started.txt; continue; }
  mkdir -p $O; s=$(date +%s); ok=0; tries=
  # tries: lambda 12 warm, 12 cold, 5 cold; LAMBDAS="2 1" (from the batch) tries only those, cold
  if [ -n "${LAMBDAS:-}" ]; then L=; for l in $LAMBDAS; do L="$L$l -,"; done; else L="12 $prev,12 -,5 -,"; fi
  n=0; IFS=, read -ra TRY <<< "${L%,}"; for a in "${TRY[@]}"; do n=$((n + 1)); set -- $a; [ -z "${LAMBDAS:-}" ] && [ $n = 2 ] && [ "$prev" = - ] && continue   # skip the duplicate cold try
    q0=$(date +%s); place $f $1 $2 $O/p$1 || { say "f$p place failed ($a)"; continue; }; q1=$(date +%s)
    w=cold; [ "$2" = - ] || w=warm; res=$(route $O $O/p$1.pos); rc=$?; q2=$(date +%s); tries="$tries$w lambda $1: $res; "
    say "f$p $w lambda $1: place $((q1 - q0)) s, route $((q2 - q1)) s, $res"
    [ $rc = 0 ] && { ok=1; echo "{\"lambda\": $1, \"start\": \"$w\", \"route\": \"$res\", \"t_place\": $((q1 - q0)), \"t_route\": $((q2 - q1)), \"t_route_all_tries\": $((q2 - s))}" > $O/route.json; break; }; done
  if [ $ok = 0 ]; then mkdir -p $K; echo "route: $tries" > $K/FAILED; rm -rf $O; prev=-; continue; fi
  cp $O/p$1.sites $OUT/.work/sites_$p; prev=$OUT/.work/sites_$p
  while [ "$(jobs -rp | wc -l)" -ge 1 ]; do wait -n; done   # one sign-off runs beside the next frame's placement and route
  ( if post $f $O; then say "f$p $(cat $K/row.txt 2> /dev/null) $([ -f $K/FAILED ] && echo SIGNOFF_FAIL || echo PASS)"
    else mkdir -p $K; { echo "post-route step failed"; tail -n 8 $O/so.log $O/m4/gen.log 2> /dev/null; } > $K/FAILED; say "f$p POST_FAIL"; fi ) &
done; wait
for f in $(seq $A $Z); do p=$(printf %05d $f); [ -f $OUT/f$p/FAILED ] && echo "$f $(head -1 $OUT/f$p/FAILED)"; done > $OUT/failed.txt
py $J/collect.py $OUT > /dev/null 2>&1; rm -rf $OUT/.work; chown -R --reference=$OUT $OUT 2> /dev/null
say "range $A-$Z end: $(ls -d $OUT/f*/row.json 2> /dev/null | wc -l) chips, $(grep -c . $OUT/failed.txt) failed, $(grep -c . $OUT/not_started.txt) not started, $(( ($(date +%s) - T0) / 60 )) min"
