`default_nettype none
`timescale 1ns / 1ps

// Song-only equivalence over two whole song loops (about 9.5M ticks):
// src/player.v with ce = 1 against the verbatim TT03 player
// (test/tt03_player_ref.v), checking the speaker on every tick and the
// song_wrap pulse against the TT03 phrase-address wrap. Run from the repo root:
//   iverilog -g2005 -o /tmp/loop.vvp test/song_loop_tb.v src/player.v \
//     src/freq_db.v src/freq_db_2.v src/phrase_db.v src/phrase_db_2.v \
//     src/phrase_id_db.v && vvp /tmp/loop.vvp
module song_loop_tb;

  reg clk   = 1'b0;
  reg reset = 1'b1;

  wire [7:0] ref_out;
  tt03_ref_player ref_i (
      .io_in ({6'b0, reset, clk}),
      .io_out(ref_out)
  );

  wire [7:0] dut_out;
  wire       dut_wrap;
  shadow1229_player dut_i (
      .io_in     ({6'b0, reset, clk}),
      .ce        (1'b1),
      .io_out    (dut_out),
      .song_wrap (dut_wrap),
      .note_start(),
      .note_div  ()
  );

  wire ref_wrap = (ref_i.counter_cycle == 2'd0) && (ref_i.n_note == 3'd0) &&
                  (ref_i.ticks == 12'd0) && (ref_i.phrase_address == 8'd255);

  integer t;
  integer max_ticks = 10000000;
  integer mismatches = 0;
  integer wrap_errors = 0;
  integer wraps = 0;
  integer first_wrap = -1;
  integer second_wrap = -1;

  initial begin
    if (!$value$plusargs("TICKS=%d", max_ticks)) max_ticks = 10000000;
    repeat (4) begin
      #5 clk = 1'b1;
      #5 clk = 1'b0;
    end
    reset = 1'b0;
    for (t = 0; t < max_ticks && wraps < 2; t = t + 1) begin
      #4;
      if (dut_wrap !== ref_wrap) begin
        wrap_errors = wrap_errors + 1;
        if (wrap_errors <= 5) $display("WRAP MISMATCH tick %0d: ref=%b dut=%b", t, ref_wrap, dut_wrap);
      end
      if (ref_wrap) begin
        wraps = wraps + 1;
        if (first_wrap < 0) first_wrap = t; else second_wrap = t;
      end
      #1 clk = 1'b1;
      #1;
      if ((dut_out[1:0] !== ref_out[1:0]) || (dut_out[7:2] !== 6'b0)) begin
        mismatches = mismatches + 1;
        if (mismatches <= 5) $display("MISMATCH tick %0d: ref=%b dut=%b", t, ref_out[1:0], dut_out[1:0]);
      end
      #4 clk = 1'b0;
    end
    $display("SONG_LOOP: ticks=%0d wraps=%0d first_wrap=%0d loop=%0d mismatches=%0d wrap_errors=%0d",
             t, wraps, first_wrap, second_wrap - first_wrap, mismatches, wrap_errors);
    if (mismatches == 0 && wrap_errors == 0 && wraps == 2)
      $display("SONG_LOOP: PASS");
    else
      $display("SONG_LOOP: FAIL");
    $finish;
  end

endmodule

`default_nettype wire

`include "test/tt03_player_ref.v"
