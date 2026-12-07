`default_nettype none
`timescale 1ns / 1ps

// Equivalence test: run the original TT03 reference player and the lean Tiny
// Tapeout wrapper side by side from the same 12 kHz clock and reset, then
// compare speaker and pin outputs tick for tick across the full song.
module compare_tb;

  reg clk = 1'b0;
  reg reset = 1'b1;          // original player reset, active high
  wire rst_n = ~reset;       // Tiny Tapeout reset, active low

  wire [7:0] original_io_out;
  wire [7:0] new_uo_out;
  wire [7:0] new_uio_out;
  wire [7:0] new_uio_oe;

  integer mismatches = 0;
  integer pin_errors = 0;
  integer toggles = 0;
  reg previous_speaker;
  integer i;

  localparam integer TOTAL_TICKS = 3000000;

  always #5 clk = ~clk;      // cycle count only

  tt03_ref_player original (
      .io_in ({6'b0, reset, clk}),
      .io_out(original_io_out)
  );

  tt_um_pcider_bad_apple dut (
      .ui_in  (8'b0),
      .uo_out (new_uo_out),
      .uio_in (8'b0),
      .uio_out(new_uio_out),
      .uio_oe (new_uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  initial begin
    repeat (10) @(posedge clk);
    @(negedge clk);
    reset = 1'b0;
    @(negedge clk);

    previous_speaker = original_io_out[0];

    for (i = 0; i < TOTAL_TICKS; i = i + 1) begin
      @(negedge clk);
      if (original_io_out[0] !== new_uo_out[0]) begin
        mismatches = mismatches + 1;
        if (mismatches <= 10)
          $display("MISMATCH tick %0d: original=%b new=%b",
                   i, original_io_out[0], new_uo_out[0]);
      end
      if ((new_uo_out[1] !== ~new_uo_out[0]) ||
          (new_uo_out[7:2] !== 6'b0) ||
          (new_uio_out !== 8'b0) ||
          (new_uio_oe !== 8'b0)) begin
        pin_errors = pin_errors + 1;
        if (pin_errors <= 10)
          $display("PIN_ERR tick %0d: uo=%b uio=%b oe=%b",
                   i, new_uo_out, new_uio_out, new_uio_oe);
      end
      if (original_io_out[0] !== previous_speaker)
        toggles = toggles + 1;
      previous_speaker = original_io_out[0];
    end

    $display("COMPARE: ticks=%0d mismatches=%0d pin_errors=%0d toggles=%0d",
             TOTAL_TICKS, mismatches, pin_errors, toggles);
    if (mismatches == 0 && pin_errors == 0 && toggles > 1000)
      $display("COMPARE: PASS");
    else
      $display("COMPARE: FAIL");
    $finish;
  end

endmodule

`default_nettype wire
