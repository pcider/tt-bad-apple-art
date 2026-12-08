`default_nettype none
`timescale 1ns / 1ps

// Fast video verification testbench:
// Uses SONG_DIV_MAX=0 (1 clock = 1 song tick at 12 kHz) to advance quickly
// through the 219 s song time base to four iconic moments, asserts pause
// (ui_in[0]=1) to freeze song + video, waits for vertical blanking so the
// frame latches tear-free, and dumps each 640x480 active frame from uo_out
// to raw binary files in test/out/ for PNG conversion and pixel-exact
// comparison against tools/gen_video_rom.py. Frames are captured with grey
// edges (ui_in[1]=0, the default) and two of them again with hard black/white
// edges (ui_in[1]=1). Bytes are the 2-bit grey level times 85.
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
    input [255:0] fname;
    integer fd;
    integer x;
    integer y;
    reg [7:0] uo_s;
    reg [7:0] px_byte;
    begin
      // Wait for VSYNC falling edge, then wait for start of active frame (vy==0, hx==0)
      @(posedge clk);
      while (dut.vga_sync_i.vy != 10'd520 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end
      // Now vy==520, hx==0; vy==522 will latch rom_kf and preload row 0.
      // Wait until vy==0, hx==0 is sampled on posedge (so NBA just updated uo_out for (0,0)).
      while (dut.vga_sync_i.vy != 10'd0 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end
      // Now the posedge where hx==0 just happened; wait #1 for registered uo_out of (0,0)!

      fd = $fopen(fname, "wb");
      if (fd == 0) begin
        $display("ERROR: failed to open %0s", fname);
        $finish;
      end

      for (y = 0; y < 480; y = y + 1) begin
        for (x = 0; x < 640; x = x + 1) begin
          #1;
          uo_s = uo_out;
          // Grey only: R1 = G1 = B1 and R0 = G0 = B0
          if (((uo_s & 8'h07) != 8'h00 && (uo_s & 8'h07) != 8'h07) ||
              ((uo_s & 8'h70) != 8'h00 && (uo_s & 8'h70) != 8'h70))
            rgb_err = rgb_err + 1;
          px_byte = {uo_s[0], uo_s[4]} * 8'd85;
          $fwrite(fd, "%c", px_byte);
          @(posedge clk);
        end
        // Skip horizontal blanking (800 - 640 = 160 cycles)
        repeat (160) @(posedge clk);
      end

      $fclose(fd);
      $display("CAPTURED %0s at song_ticks=%0d (kf_song=%0d, rom_kf=%0d)",
               fname, cur_ticks, dut.video_core_i.kf_song, dut.video_core_i.rom_kf);
    end
  endtask

  initial begin
    cur_ticks = 0;
    rgb_err = 0;
    rst_n = 1'b0;
    ui_in = 8'b0;
    repeat (10) @(posedge clk);
    rst_n = 1'b1;

    // Capture 4 iconic song times: 14s (168k ticks), 29s (348k), 60s (720k), 121s (1452k)
    advance_song_ticks(168000);
    capture_frame("test/out/frame_014s.raw");

    advance_song_ticks(348000);
    capture_frame("test/out/frame_029s.raw");

    advance_song_ticks(720000);
    capture_frame("test/out/frame_060s.raw");
    ui_in[1] = 1'b1;
    capture_frame("test/out/frame_060s_hard.raw");
    ui_in[1] = 1'b0;

    advance_song_ticks(1452000);
    capture_frame("test/out/frame_121s.raw");
    ui_in[1] = 1'b1;
    capture_frame("test/out/frame_121s_hard.raw");
    ui_in[1] = 1'b0;

    $display("TB_VIDEO: rgb_err=%0d", rgb_err);
    if (rgb_err == 0)
      $display("TB_VIDEO: DONE");
    else
      $display("TB_VIDEO: FAIL");
    $finish;
  end

endmodule

`default_nettype wire
