`default_nettype none

// Enhanced audio mode (ui[2] = 1) checks.
// Part 1: audio_synth on its own: register reset, mid-rail idle density,
//         envelope reset and decay to exactly 0, zero-DC sigma-delta density
//         at every envelope level for pulse=1 and pulse=0, rest clamping,
//         pulse edge threshold, and mode 0 square-wave pass-through.
// Part 2: the whole chip with SONG_DIV_MAX=0 (one song tick per clock) and
//         ui_in = 8'b0000_0100, dumping 2 bytes per tick to OUT:
//         {note_start, speaker, pulse, amp[4:0]} and tone_period.
module tb_synth;

  reg clk = 1'b0;
  always #5 clk = ~clk;

  // ---------------- Part 1: audio_synth unit ----------------
  reg        rst_n = 1'b0;
  reg        u_mode = 1'b1;
  reg        u_speaker = 1'b0;
  reg  [7:0] u_count = 8'd0;
  reg  [7:0] u_period = 8'd0;
  reg        u_note_start = 1'b0;
  reg        u_env_tick = 1'b0;
  wire       u_audio;

  audio_synth u (
      .clk        (clk),
      .rst_n      (rst_n),
      .mode_in    (u_mode),
      .speaker    (u_speaker),
      .tone_count (u_count),
      .tone_period(u_period),
      .note_start (u_note_start),
      .env_tick   (u_env_tick),
      .audio      (u_audio)
  );

  // ---------------- Part 2: whole chip, enhanced mode ----------------
  reg        top_rst_n = 1'b0;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  tt_um_pcider_bad_apple_vga #(
      .SONG_DIV_MAX(12'd0)
  ) dut (
      .ui_in  (8'b0000_0100),
      .uo_out (uo_out),
      .uio_in (8'b0),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (top_rst_n)
  );

  integer      errors = 0;
  integer      i;
  integer      k;
  integer      ones;
  integer      ones_lo;
  integer      steps;
  integer      fd;
  integer      ticks;
  integer      target_ticks;
  integer      diff_errors = 0;
  integer      oe_errors = 0;
  integer      note_starts = 0;
  reg [5:0]    prev_vol;
  reg [4:0]    lvl;
  reg [1023:0] out_path;

  task tick_env;
    begin
      @(negedge clk);
      u_env_tick = 1'b1;
      @(negedge clk);
      u_env_tick = 1'b0;
    end
  endtask

  // Count output ones over 256 clocks (2 full 128-clock sigma-delta cycles)
  task count_ones;
    begin
      @(negedge clk);
      @(negedge clk);
      ones = 0;
      for (k = 0; k < 256; k = k + 1) begin
        @(negedge clk);
        ones = ones + u_audio;
      end
    end
  endtask

  initial begin
    if (!$value$plusargs("OUT=%s", out_path)) begin
      out_path = "test/audio/out/synth_ticks.bin";
    end
    if (!$value$plusargs("TICKS=%d", target_ticks)) begin
      target_ticks = 2628840;
    end

    // ---- Part 1 ----
    repeat (4) @(posedge clk);
    if (u.vol !== 6'd0 || u.acc !== 7'd0 || u.sd_out !== 1'b0 || u.mode !== 1'b0) begin
      $display("SYNTH_UNIT: ERROR registers not reset while rst_n=0");
      errors = errors + 1;
    end
    @(negedge clk);
    rst_n = 1'b1;
    @(negedge clk);
    if (u.vol !== 6'd0 || u.mode !== 1'b1) begin
      $display("SYNTH_UNIT: ERROR post-reset state vol=%0d mode=%b", u.vol, u.mode);
      errors = errors + 1;
    end

    // Idle at vol=0: exact mid-rail 64/128 -> 128 ones in 256 clocks
    count_ones;
    if (ones != 128) begin
      $display("SYNTH_UNIT: ERROR idle density %0d/256 (want 128)", ones);
      errors = errors + 1;
    end

    // Note start: vol = 42, amp = 21, pulse high (count 154 >= quarter 115)
    u_speaker = 1'b1;
    u_count   = 8'd154;
    u_period  = 8'd154;
    u_note_start = 1'b1;
    @(negedge clk);
    u_note_start = 1'b0;
    if (u.vol !== 6'd42) begin
      $display("SYNTH_UNIT: ERROR vol=%0d after note start (want 42)", u.vol);
      errors = errors + 1;
    end

    // Decay to 0, verifying both pulse=1 (64+3*amp) and pulse=0 (64-amp) densities
    steps = 0;
    $write("SYNTH_UNIT: envelope");
    while (u.vol != 6'd0 && steps < 64) begin
      lvl = u.vol[5:1];
      u_speaker = 1'b1;
      u_count   = 8'd154;
      count_ones;
      if (ones != 2 * (64 + 3 * lvl)) begin
        $display("\nSYNTH_UNIT: ERROR pulse=1 density %0d/256 at amp=%0d (want %0d)",
                 ones, lvl, 2 * (64 + 3 * lvl));
        errors = errors + 1;
      end
      u_speaker = 1'b0;
      count_ones;
      ones_lo = ones;
      if (ones_lo != 2 * (64 - lvl)) begin
        $display("\nSYNTH_UNIT: ERROR pulse=0 density %0d/256 at amp=%0d (want %0d)",
                 ones_lo, lvl, 2 * (64 - lvl));
        errors = errors + 1;
      end
      $write(" %0d", u.vol);
      prev_vol = u.vol;
      tick_env;
      steps = steps + 1;
      if (u.vol >= prev_vol) begin
        $display("\nSYNTH_UNIT: ERROR vol %0d -> %0d not decreasing", prev_vol, u.vol);
        errors = errors + 1;
      end
    end
    $display(" 0 (%0d ticks)", steps);
    for (i = 0; i < 8; i = i + 1) begin
      tick_env;
    end
    count_ones;
    if (u.vol !== 6'd0 || ones != 128) begin
      $display("SYNTH_UNIT: ERROR vol=%0d ones=%0d after extra ticks at 0", u.vol, ones);
      errors = errors + 1;
    end

    // Rest (tone_period = 0) at full volume: clamped to mid-rail 64/128
    u_note_start = 1'b1;
    @(negedge clk);
    u_note_start = 1'b0;
    u_period  = 8'd0;
    u_count   = 8'd0;
    u_speaker = 1'b0;
    count_ones;
    if (ones != 128) begin
      $display("SYNTH_UNIT: ERROR rest density %0d/256 (want 128)", ones);
      errors = errors + 1;
    end

    // Pulse edge: count >= 100/2 + 100/4 = 75 only
    u_speaker = 1'b1;
    u_period  = 8'd100;
    u_count   = 8'd74;
    count_ones;
    if (ones != 2 * (64 - 21)) begin
      $display("SYNTH_UNIT: ERROR count=74 period=100 density %0d (want %0d)", ones, 2 * 43);
      errors = errors + 1;
    end
    u_count = 8'd75;
    count_ones;
    if (ones != 2 * (64 + 63)) begin
      $display("SYNTH_UNIT: ERROR count=75 period=100 density %0d (want %0d)", ones, 2 * 127);
      errors = errors + 1;
    end

    // Mode 0: audio is the speaker input, one clock after the mode change
    @(negedge clk);
    u_mode = 1'b0;
    @(negedge clk);
    for (i = 0; i < 1000; i = i + 1) begin
      u_speaker = $random;
      #1;
      if (u_audio !== u_speaker) begin
        errors = errors + 1;
      end
      @(negedge clk);
    end

    if (errors == 0) begin
      $display("SYNTH_UNIT: PASS");
    end else begin
      $display("SYNTH_UNIT: FAIL (%0d errors)", errors);
    end

    // ---- Part 2 ----
    fd = $fopen(out_path, "wb");
    if (fd == 0) begin
      $display("SYNTH_TB: ERROR failed to open output file");
      $finish;
    end
    repeat (4) @(posedge clk);
    @(negedge clk);
    top_rst_n = 1'b1;
    for (ticks = 0; ticks < target_ticks; ticks = ticks + 1) begin
      @(posedge clk);
      #1;
      if (uio_oe !== 8'b1100_0000) begin
        oe_errors = oe_errors + 1;
      end
      if (uio_out[6] !== ~uio_out[7]) begin
        diff_errors = diff_errors + 1;
      end
      if (dut.note_start) begin
        note_starts = note_starts + 1;
      end
      $fwrite(fd, "%c%c",
              {dut.note_start, dut.player_out[0], dut.audio_synth_i.pulse,
               dut.audio_synth_i.amp},
              dut.tone_period);
    end
    $fclose(fd);

    $display("SYNTH_TB: ticks=%0d note_starts=%0d oe_err=%0d diff_err=%0d",
             target_ticks, note_starts, oe_errors, diff_errors);
    if (errors == 0 && oe_errors == 0 && diff_errors == 0 && note_starts > 800) begin
      $display("SYNTH_TB: PASS");
    end else begin
      $display("SYNTH_TB: FAIL");
    end
    $finish;
  end

endmodule

`default_nettype wire
