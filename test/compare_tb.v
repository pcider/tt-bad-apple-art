`default_nettype none
`timescale 1ns / 1ps

// Equivalence and timing test against the verbatim TT03 player (test/tt03_player_ref.v,
// included below; run from the repo root like every other test command):
// 1) Runs the original 12 kHz player side by side with tt_um_pcider_bad_apple_vga
//    (default 25.175 MHz / 2098 divider) to verify exact clock-enable rate
//    within 0.01% of 12 kHz and cycle-accurate speaker equivalence.
// 2) Runs 300,000 song ticks with SONG_DIV_MAX=1 to verify identical note
//    sequence, differential audio outputs, and 0 mismatches across 25 seconds.
module compare_tb;

  reg clk = 1'b0;
  reg orig_clk = 1'b0;
  reg reset = 1'b1;
  wire rst_n = ~reset;

  always #5 clk = ~clk;

  // Original TT03 player running directly at 12 kHz (ce = 1'b1).
  wire [7:0] orig_io_out;
  tt03_ref_player original (
      .io_in ({6'b0, reset, orig_clk}),
      .io_out(orig_io_out)
  );

  // Full-rate DUT with default 25.175 MHz -> 12 kHz divider (SONG_DIV_MAX=2097).
  wire [7:0] real_uo_out;
  wire [7:0] real_uio_out;
  wire [7:0] real_uio_oe;
  tt_um_pcider_bad_apple_vga dut_real (
      .ui_in  (8'b0),
      .uo_out (real_uo_out),
      .uio_in (8'b0),
      .uio_out(real_uio_out),
      .uio_oe (real_uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  // Fast-divider DUT (SONG_DIV_MAX=1 -> 1 enable every 2 clocks) for 300k ticks.
  wire [7:0] fast_uo_out;
  wire [7:0] fast_uio_out;
  wire [7:0] fast_uio_oe;
  tt_um_pcider_bad_apple_vga #(
      .SONG_DIV_MAX(12'd1)
  ) dut_fast (
      .ui_in  (8'b0),
      .uo_out (fast_uo_out),
      .uio_in (8'b0),
      .uio_out(fast_uio_out),
      .uio_oe (fast_uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  // Separate original instance stepped on dut_real's song_en.
  reg orig_real_clk = 1'b0;
  wire [7:0] orig_real_out;
  tt03_ref_player original_real (
      .io_in ({6'b0, reset, orig_real_clk}),
      .io_out(orig_real_out)
  );

  integer mismatches = 0;
  integer real_mismatches = 0;
  integer diff_errors = 0;
  integer toggles = 0;
  reg prev_speaker;
  integer i;
  integer real_ticks = 0;
  integer first_en_cycle = -1;
  integer second_en_cycle = -1;
  integer fast_cycles = 0;
  integer div_period = 0;
  real    measured_hz;
  real    err_pct;

  initial begin
    // Reset all instances synchronously
    reset = 1'b1;
    for (i = 0; i < 10; i = i + 1) begin
      @(posedge clk);
      orig_clk = 1'b1;
      orig_real_clk = 1'b1;
      @(negedge clk);
      orig_clk = 1'b0;
      orig_real_clk = 1'b0;
    end
    reset = 1'b0;

    // Phase 1: Check 300,000 song ticks on dut_fast (SONG_DIV_MAX=1)
    prev_speaker = orig_io_out[0];
    for (i = 0; i < 300000; i = i + 1) begin
      // Cycle 0: song_div == 0 (no enable)
      @(posedge clk);
      @(negedge clk);
      // Cycle 1: song_div == 1 (song_en == 1)
      @(posedge clk);
      orig_clk = 1'b1;
      #1;
      if (orig_io_out[0] !== fast_uio_out[7]) begin
        mismatches = mismatches + 1;
        if (mismatches <= 10)
          $display("FAST MISMATCH tick %0d: original=%b dut=%b",
                   i, orig_io_out[0], fast_uio_out[7]);
      end
      if ((fast_uio_out[6] !== ~fast_uio_out[7]) || (fast_uio_oe !== 8'b1100_0000))
        diff_errors = diff_errors + 1;
      if (orig_io_out[0] !== prev_speaker)
        toggles = toggles + 1;
      prev_speaker = orig_io_out[0];
      @(negedge clk);
      orig_clk = 1'b0;
    end

    // Phase 2: Re-reset and verify default divider (2098) rate and equivalence
    reset = 1'b1;
    for (i = 0; i < 10; i = i + 1) begin
      @(posedge clk);
      orig_real_clk = 1'b1;
      @(negedge clk);
      orig_real_clk = 1'b0;
    end
    reset = 1'b0;

    fast_cycles = 0;
    real_ticks = 0;
    while (real_ticks < 2500) begin
      @(posedge clk);
      if (dut_real.song_en) begin
        if (first_en_cycle < 0)
          first_en_cycle = fast_cycles;
        else if (second_en_cycle < 0)
          second_en_cycle = fast_cycles;
        orig_real_clk = 1'b1;
        #1;
        if (orig_real_out[0] !== real_uio_out[7]) begin
          real_mismatches = real_mismatches + 1;
          if (real_mismatches <= 10)
            $display("REAL MISMATCH tick %0d: original=%b dut=%b",
                     real_ticks, orig_real_out[0], real_uio_out[7]);
        end
        if ((real_uio_out[6] !== ~real_uio_out[7]) || (real_uio_oe !== 8'b1100_0000))
          diff_errors = diff_errors + 1;
        real_ticks = real_ticks + 1;
      end
      @(negedge clk);
      orig_real_clk = 1'b0;
      fast_cycles = fast_cycles + 1;
    end

    div_period = second_en_cycle - first_en_cycle;
    measured_hz = 25175000.0 / div_period;
    err_pct = ((measured_hz - 12000.0) / 12000.0) * 100.0;
    if (err_pct < 0.0) err_pct = -err_pct;

    $display("COMPARE: fast_ticks=300000 mismatches=%0d toggles=%0d", mismatches, toggles);
    $display("COMPARE: real_ticks=%0d real_mismatches=%0d div_period=%0d rate=%.3fHz err=%.5f%% diff_err=%0d",
             real_ticks, real_mismatches, div_period, measured_hz, err_pct, diff_errors);

    if (mismatches == 0 && real_mismatches == 0 && diff_errors == 0 &&
        toggles > 1000 && err_pct < 0.01)
      $display("COMPARE: PASS");
    else
      $display("COMPARE: FAIL");
    $finish;
  end

endmodule

`default_nettype wire

`include "test/tt03_player_ref.v"
