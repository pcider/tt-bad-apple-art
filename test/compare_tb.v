`default_nettype none
`timescale 1ns / 1ps

// Equivalence smoke test: run the original TT03 player and the new Tiny
// Tapeout wrapper side by side from the same clock and reset, then compare
// the speaker outputs cycle by cycle.
module compare_tb;

  reg clk = 1'b0;
  reg reset = 1'b1;          // original player reset, active high
  wire rst_n = ~reset;       // Tiny Tapeout reset, active low

  wire [7:0] original_io_out;
  wire [7:0] new_uo_out;

  integer mismatches = 0;
  integer toggles = 0;
  reg previous_speaker;
  integer i;

  always #5 clk = ~clk;      // 100 MHz simulation clock; only cycle count matters

  // Original top module, driven directly with its active-high reset.
  shadow1229_player original (
      .io_in ({6'b0, reset, clk}),
      .io_out(original_io_out)
  );

  // New Tiny Tapeout wrapper.
  tt_um_pcider_bad_apple dut (
      .ui_in  (8'b0),
      .uo_out (new_uo_out),
      .uio_in (8'b0),
      .uio_out(),
      .uio_oe (),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  initial begin
    // Hold reset for ten cycles, then release it on a falling edge so both
    // designs start from the same state.
    repeat (10) @(posedge clk);
    @(negedge clk);
    reset = 1'b0;
    @(negedge clk);

    previous_speaker = original_io_out[0];

    for (i = 0; i < 300000; i = i + 1) begin
      @(negedge clk);
      if (original_io_out[0] !== new_uo_out[0]) begin
        mismatches = mismatches + 1;
        if (mismatches <= 10)
          $display("MISMATCH cycle %0d: original=%b new=%b",
                   i, original_io_out[0], new_uo_out[0]);
      end
      if (original_io_out[0] !== previous_speaker)
        toggles = toggles + 1;
      previous_speaker = original_io_out[0];
    end

    $display("COMPARE: cycles=300000 mismatches=%0d toggles=%0d",
             mismatches, toggles);
    if (mismatches == 0 && toggles > 1000)
      $display("COMPARE: PASS");
    else
      $display("COMPARE: FAIL");
    $finish;
  end

endmodule
