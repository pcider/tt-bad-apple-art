# route one placement from scratch. env POS (canvas = the post-CTS placement), OUT, THREADS
source /w/route/common.tcl
read_def /w/s3/k175_postcts.def
drop_fill; grt_setup
if {[file tail $::env(POS)] ne "canvas"} { load_pos $::env(POS) }
puts "HPWL [hpwl]"
region_adjust
tic; global_route -congestion_iterations 50 -allow_congestion -verbose; toc grt
catch {repair_antennas gf180mcu_fd_sc_mcu7t5v0__antenna -iterations 3 -ratio_margin 10 -allow_congestion -jumper_only} e; toc grt_ant
drt main [expr {[info exists ::env(ITERS)] ? $::env(ITERS) : 40}]
write_db $::env(OUT)/main.odb
# polish: a second DRT on the routed DB keeps every wire (verified: 0 violations, same wirelength when nothing changed)
# and reworks only around the residual violations, so a run stuck at a few shorts finishes instead of timing out
set left 0; catch { set fh [open $::env(OUT)/main.drc]; set left [regexp -all {violation type} [read $fh]]; close $fh }; puts "LEFT_AFTER_MAIN $left"
if {$left > 0} { drt polish 24; write_db $::env(OUT)/main.odb }
catch wirestats e; catch ant_fix e; puts "AF $e"; catch wirestats
write_db $::env(OUT)/routed.odb; write_def $::env(OUT)/routed.def
puts "SCRATCH_DONE"
