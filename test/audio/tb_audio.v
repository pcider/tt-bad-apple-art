`default_nettype none

// Fast song-level RTL audio capture for tt_um_pcider_bad_apple_vga.
// Overrides SONG_DIV_MAX=0 so each clock cycle advances the player by one
// 12 kHz song tick, recording uio_out[7] packed 8 ticks per byte (LSB first).
module tb_audio;

  reg        clk   = 1'b0;
  reg        rst_n = 1'b0;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  always #5 clk = ~clk;

  tt_um_pcider_bad_apple_vga #(
      .SONG_DIV_MAX(12'd0)
  ) dut (
      .ui_in  (8'b0),
      .uo_out (uo_out),
      .uio_in (8'b0),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  integer      fd;
  integer      ticks = 0;
  integer      target_ticks = 2628840;
  integer      diff_errors = 0;
  integer      oe_errors = 0;
  integer      toggles = 0;
  integer      last_toggle_tick = -1;
  reg          prev_bit = 1'b0;
  reg [7:0]    pack_byte = 8'd0;
  integer      pack_idx = 0;
  integer      i;
  reg [1023:0] out_path;

  initial begin
    if (!$value$plusargs("OUT=%s", out_path)) begin
      out_path = "test/audio/out/ours_ticks.bin";
    end
    if (!$value$plusargs("TICKS=%d", target_ticks)) begin
      target_ticks = 2628840;
    end

    fd = $fopen(out_path, "wb");
    if (fd == 0) begin
      $display("AUDIO_TB: ERROR failed to open output file");
      $finish;
    end

    // Synchronous reset
    rst_n = 1'b0;
    for (i = 0; i < 4; i = i + 1) begin
      @(posedge clk);
    end
    @(negedge clk);
    rst_n = 1'b1;

    // Capture uio_out[7] on each 12 kHz song tick
    for (ticks = 0; ticks < target_ticks; ticks = ticks + 1) begin
      @(posedge clk);
      #1;
      if (uio_oe !== 8'b1100_0000) begin
        oe_errors = oe_errors + 1;
      end
      if (uio_out[6] !== ~uio_out[7]) begin
        diff_errors = diff_errors + 1;
      end
      if (ticks > 0 && uio_out[7] !== prev_bit) begin
        toggles = toggles + 1;
        last_toggle_tick = ticks;
      end
      prev_bit = uio_out[7];

      pack_byte[pack_idx] = uio_out[7];
      pack_idx = pack_idx + 1;
      if (pack_idx == 8) begin
        $fwrite(fd, "%c", pack_byte);
        pack_byte = 8'd0;
        pack_idx = 0;
      end
    end

    if (pack_idx > 0) begin
      $fwrite(fd, "%c", pack_byte);
    end
    $fclose(fd);

    $display("AUDIO_TB: ticks=%0d dur_12k=%.6fs dur_chip=%.6fs last_toggle=%0d toggles=%0d oe_err=%0d diff_err=%0d",
             target_ticks, target_ticks / 12000.0, target_ticks * 2098.0 / 25175000.0,
             last_toggle_tick, toggles, oe_errors, diff_errors);
    if (oe_errors != 0 || diff_errors != 0 || toggles < 10000) begin
      $display("AUDIO_TB: FAIL");
      $finish;
    end
    $display("AUDIO_TB: PASS");
    $finish;
  end

endmodule

`default_nettype wire
