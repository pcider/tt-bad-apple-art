`default_nettype none
`timescale 1ns / 1ps

// Fast video verification testbench:
// Uses SONG_DIV_MAX=0 (1 clock = 1 song tick at 12 kHz) to advance quickly
// through the 219 s song time base to many song times, asserts pause
// (ui_in[0]=1) to freeze song + video, waits for vertical blanking so the
// frame latches tear-free, and dumps each 640x480 active frame from uo_out
// to raw binary files in test/out/ for PNG conversion and pixel-exact
// comparison against the transform reference in tools/gen_transform.py.
module tb_video;

  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg [7:0] ui_in = 8'b0;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  always #5 clk = ~clk;

  tt_um_pcider_bad_apple_vga #(
      .SONG_DIV_MAX(12'd0)
  ) dut (
      .ui_in  (ui_in),
      .uo_out (uo_out),
      .uio_in (8'b0),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  integer cur_ticks;
  integer rgb_err;

  task advance_song_ticks;
    input integer target_ticks;
    begin
      ui_in[0] = 1'b0;
      while (cur_ticks < target_ticks) begin
        @(posedge clk);
        cur_ticks = cur_ticks + 1;
      end
      ui_in[0] = 1'b1; // Freeze song + video while capturing frame
    end
  endtask

  task capture_frame;
    input [511:0] fname;
    input         hard_mode;
    input         want_odd;
    integer fd;
    integer x;
    integer y;
    reg [7:0] uo_s;
    reg [1:0] px_2b;
    reg [7:0] px_byte;
    begin
      ui_in[1] = hard_mode;
      // Wait for vy==520, hx==0 with frame_odd == ~want_odd so vy==522 toggles it to want_odd
      @(posedge clk);
      while (dut.vga_sync_i.vy != 10'd520 || dut.vga_sync_i.hx != 10'd0 ||
             dut.video_core_i.frame_odd == want_odd) begin
        @(posedge clk);
      end
      // Now vy==520, hx==0; vy==522 will latch rom_kf, toggle frame_odd, and preload row 0.
      // Wait until vy==0, hx==0 is sampled on posedge (so NBA just updated uo_out for (0,0)).
      while (dut.vga_sync_i.vy != 10'd0 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end
      if (dut.video_core_i.frame_odd !== want_odd) begin
        $display("ERROR: frame_odd mismatch for %0s: got %0d want %0d",
                 fname, dut.video_core_i.frame_odd, want_odd);
        rgb_err = rgb_err + 1;
      end

      fd = $fopen(fname, "wb");
      if (fd == 0) begin
        $display("ERROR: failed to open %0s", fname);
        $finish;
      end

      for (y = 0; y < 480; y = y + 1) begin
        for (x = 0; x < 640; x = x + 1) begin
          #1;
          uo_s = uo_out;
          // R1==G1==B1 in uo[2:0] and R0==G0==B0 in uo[6:4]
          if ((uo_s[2:0] != 3'b000 && uo_s[2:0] != 3'b111) ||
              (uo_s[6:4] != 3'b000 && uo_s[6:4] != 3'b111))
            rgb_err = rgb_err + 1;
          if (hard_mode && (uo_s[0] != uo_s[4]))
            rgb_err = rgb_err + 1;
          px_2b = {uo_s[0], uo_s[4]};
          px_byte = {px_2b, px_2b, px_2b, px_2b};
          $fwrite(fd, "%c", px_byte);
          @(posedge clk);
        end
        // Skip horizontal blanking (800 - 640 = 160 cycles)
        repeat (160) @(posedge clk);
      end

      $fclose(fd);
      $display("CAPTURED %0s at song_ticks=%0d (kf_song=%0d, rom_kf=%0d, hard=%0d, odd=%0d)",
               fname, cur_ticks, dut.video_core_i.kf_song, dut.video_core_i.rom_kf,
               hard_mode, dut.video_core_i.frame_odd);
    end
  endtask

  initial begin
    cur_ticks = 0;
    rgb_err = 0;
    rst_n = 1'b0;
    ui_in = 8'b0;
    repeat (10) @(posedge clk);
    rst_n = 1'b1;

    // Smooth (even + odd dither phase) and hard captures at three song times in the middle
    // of a frame, and hard captures 5 song ticks either side of frame changes: the first
    // change, the short (one-moment, 400-tick) frames 25-26 and 63-67, and the last frame.
    // Frame f holds from song tick 400 * bounds[f-1] - LEAD_TICKS (352), see
    // tools/gen_transform.py frame_ticks; render_and_compare.py checks every capture.
    advance_song_ticks(19643);
    capture_frame("test/out/edge_f000_end_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(19653);
    capture_frame("test/out/edge_f001_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(168000);
    capture_frame("test/out/frame_014s.raw", 1'b0, 1'b0);
    capture_frame("test/out/frame_014s_odd.raw", 1'b0, 1'b1);
    capture_frame("test/out/frame_014s_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(327253);
    capture_frame("test/out/edge_f025_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(327643);
    capture_frame("test/out/edge_f025_end_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(327653);
    capture_frame("test/out/edge_f026_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(328053);
    capture_frame("test/out/edge_f027_start_hard.raw", 1'b1, 1'b0);
    capture_frame("test/out/edge_f027_start.raw", 1'b0, 1'b0);
    advance_song_ticks(674053);
    capture_frame("test/out/edge_f063_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(674453);
    capture_frame("test/out/edge_f064_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(675243);
    capture_frame("test/out/edge_f065_end_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(675253);
    capture_frame("test/out/edge_f066_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(676053);
    capture_frame("test/out/edge_f068_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(780000);
    capture_frame("test/out/frame_065s.raw", 1'b0, 1'b0);
    capture_frame("test/out/frame_065s_odd.raw", 1'b0, 1'b1);
    capture_frame("test/out/frame_065s_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(1505000);
    capture_frame("test/out/frame_125s.raw", 1'b0, 1'b0);
    capture_frame("test/out/frame_125s_odd.raw", 1'b0, 1'b1);
    capture_frame("test/out/frame_125s_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(2606443);
    capture_frame("test/out/edge_f344_end_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(2606453);
    capture_frame("test/out/edge_f345_start_hard.raw", 1'b1, 1'b0);
    advance_song_ticks(2628000);
    capture_frame("test/out/edge_f345_song_end_hard.raw", 1'b1, 1'b0);

    $display("TB_VIDEO: rgb_err=%0d", rgb_err);
    if (rgb_err == 0)
      $display("TB_VIDEO: DONE");
    else
      $display("TB_VIDEO: FAIL");
    $finish;
  end

endmodule

`default_nettype wire
