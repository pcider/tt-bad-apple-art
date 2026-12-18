#!/bin/bash
# assemble job_bundle/ (every input run_frames.sh reads) next to job/; run on the node. -> job_bundle/, job_bundle.tar.zst
set -e; cd "$(dirname "$0")/.."; B=job_bundle; rm -rf $B; P=$(readlink -f ../../ciel_root/gf180mcuD); L=gf180mcu_fd_sc_mcu7t5v0
rs() { rsync -a --exclude __pycache__ "$@"; }
R=$B/pdk/gf180mcuD/libs.ref/$L; mkdir -p $R/lib $B/pdk/gf180mcuD/libs.tech/klayout $B/pdk_deck/gf180mcuD/libs.tech/klayout/tech $B/builds/k175/runs/wokwi/final
for d in lef techlef gds spice mag maglef verilog cdl; do rs $P/libs.ref/$L/$d $R/; done
cp $P/libs.ref/$L/lib/*.lib $R/lib/   # every corner: LibreLane checks all LIB paths of the PDK config
for t in magic netgen openlane; do rs $P/libs.tech/$t $B/pdk/gf180mcuD/libs.tech/; done; rs --exclude lvs --exclude pymacros --exclude testing $P/libs.tech/klayout/ $B/pdk/gf180mcuD/libs.tech/klayout/
rs --exclude testing ../../pdk/gf180mcuD/libs.tech/klayout/tech/drc $B/pdk_deck/gf180mcuD/libs.tech/klayout/tech/
rs ../../builds/ls64p-k175-noguard/runs/wokwi/final/sdc $B/builds/k175/runs/wokwi/final/
V=$B/v1/v2; mkdir -p $B/v1/render $V/full/opt2 $V/s3 $V/render $V/route $V/place2 $V/checks $V/sta $V/node $V/m4d
cp ../gen_frames.py $B/v1/; cp ../render/compose.py ../render/raster.py $B/v1/render/
cp canvas_cfg.py gen_frames_v2.py reroute.py silicon_clip.py fill_picture.py $V/; sed -i "s|os.path.expanduser('~/.ciel/ciel/gf180mcu/versions/[0-9a-f]*/gf180mcuD')|'/pdk/gf180mcuD'|" $V/fill_picture.py; cp full/opt2/base.pos $V/full/opt2/
cp s3/k175_postcts.def s3/render3.py $V/s3/; cp render/render_v2.py render/render_clip.py $V/render/
cp route/common.tcl route/scratch.tcl route/fill.tcl route/fillplan.py route/base.pos $V/route/; rs route/design $V/route/
cp place2/net.txt place2/topos.py place2/maps.py place2/eco2.tcl $V/place2/; cp checks/check_conn_v2.py checks/rdbcount.py checks/pmap $V/checks/
cp sta/make_def.py $V/sta/; cp node/sta_k175.tcl $V/node/; cp m4d/drc.tcl m4d/extract.tcl m4d/lvs.tcl $V/m4d/; rs farm/masks $B/
cp ../../ciel_root/ciel/gf180mcu/versions/*/gf180mcuD/../LICENSE $B/pdk/ 2> /dev/null || true
echo "frame masks: farm/make_masks.py; PDK: gf180mcu (Apache 2.0), subset; design: Tiny Tapeout tile tt_um_pcider_bad_apple_vga" > $B/SOURCES.txt
grep -rIlE "/home/|/Users/|ciel/gf180mcu/versions" $B --exclude=gf180mcuD.tcl && echo "PATH_FOUND (above)" || echo "no home paths (the upstream magic gf180mcuD.tcl carries its build path; PDK_ROOT overrides it)"
du -sh $B $B/* $B/pdk/gf180mcuD/libs.ref/$L/* $B/pdk/gf180mcuD/libs.tech/* | sort -h | tail -14
tar -C . -cf - $B | zstd -q -T4 -19 -f -o job_bundle.tar.zst; ls -la job_bundle.tar.zst; echo BUNDLE_DONE
