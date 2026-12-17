set PDKL /pdk/libs.ref/gf180mcu_fd_sc_mcu7t5v0
read_lef $PDKL/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef
read_lef $PDKL/lef/gf180mcu_fd_sc_mcu7t5v0.lef
proc drop_fill {} { foreach i [[ord::get_db_block] getInsts] { if {[regexp {__(fill|fillcap)_[0-9]+$} [[$i getMaster] getName]]} { odb::dbInst_destroy $i } } }
proc signets {} { set o {}; foreach n [[ord::get_db_block] getNets] { if {[$n getSigType] ni {POWER GROUND}} { lappend o $n } }; return $o }
proc hpwl {} { set s 0; foreach n [signets] { set b [$n getTermBBox]; set s [expr {$s + [$b xMax]-[$b xMin]+[$b yMax]-[$b yMin]}] }; return [expr {$s/2000.0}] }
# place cells from a .pos file; returns the instances whose location or orientation changed
proc load_pos {p} {
  set block [ord::get_db_block]; set fh [open $p]; set ch {}
  foreach l [split [string trim [read $fh]] \n] { lassign $l nm m x y o w h s; if {$s ne "PLACED"} continue
    set i [$block findInst $nm]; lassign [$i getLocation] a b
    if {$a != $x || $b != $y || [$i getOrient] ne $o} { $i setPlacementStatus PLACED; $i setOrient $o; $i setLocation $x $y; lappend ch $i } }
  close $fh; return $ch }
proc grt_setup {} { set_routing_layers -signal Metal2-Metal4 -clock Metal2-Metal4; set_global_routing_layer_adjustment * 0.3; set_macro_extension 0 }
set T0 [clock milliseconds]
proc tic {} { set ::T0 [clock milliseconds] }
proc toc {k} { puts "TT $k [format %.2f [expr {([clock milliseconds]-$::T0)/1000.0}]]"; flush stdout; set ::T0 [clock milliseconds] }
proc drt {k iters} { set_thread_count $::env(THREADS); tic
  set st [expr {[info exists ::env(DRC_STEP)] ? $::env(DRC_STEP) : 0}]
  detailed_route -droute_end_iter $iters -or_seed 42 -verbose 1 -output_drc $::env(OUT)/$k.drc -drc_report_iter_step $st; toc drt_$k }
# routing-only hotspot repair: derate every routing layer inside the rectangles of $::env(GRT_ADJ) (lines: x1 y1 x2 y2 um)
proc region_adjust {} { if {![info exists ::env(GRT_ADJ)]} return
  set fh [open $::env(GRT_ADJ)]; foreach l [split [string trim [read $fh]] \n] { if {$l eq ""} continue
    foreach ly {Metal2 Metal3 Metal4} { set_global_routing_region_adjustment $l -layer $ly -adjustment 0.6 } }; close $fh; puts "REGION_ADJ done" }
# antenna repair after detailed route with jumpers only (no diodes: every frame keeps the same netlist)
proc ant_fix {} {
  for {set i 1} {$i <= 3} {incr i} {
    set n [check_antennas]; puts "ANT iter $i violations $n"; if {!$n} break
    tic; catch {repair_antennas gf180mcu_fd_sc_mcu7t5v0__antenna -ratio_margin 10 -allow_congestion -jumper_only} e; toc antfix_$i
    drt ant$i 64
  }
  puts "ANT final [check_antennas]"
}
proc wirestats {} { set un {}; foreach n [signets] { if {[$n getWire] eq "NULL"} { set c [expr {[llength [$n getITerms]] + [llength [$n getBTerms]]}]; if {$c > 1} { lappend un [$n getName] } } }; puts "WS unrouted [llength $un] [lrange $un 0 4]" }
