`default_nettype none
`timescale 1ns / 1ps

// Fast video verification testbench (checkerboard interlace):
// Uses SONG_DIV_MAX=0 (1 clock = 1 song tick at 12 kHz) to advance quickly
// through the 219 s song time base.  It counts song ticks (song_en pulses),
// stops at each target tick with pause (ui_in[0]=1) to freeze song + video,
// waits for vertical blanking so the frame latches tear-free, and dumps the
// 640x480 active frame from uo_out to raw binary files in test/out/.  Targets
// include the last tick before and the first tick of several half-frame
// switches, the song end and the first ticks after the song wraps.
// test/out/manifest.txt lists name, ticks since reset or wrap and kf_song for
// test/render_and_compare.py, which compares pixel for pixel against the
// reference renderer in tools/gen_video_rom.py.
// Song ticks from reset to the song_wrap pulse (TT03 phrase counter wrap)
`ifndef SONG_END_TICKS
`define SONG_END_TICKS 4743369
`endif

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

  // Song ticks since reset, and the tick count right after the song wrapped
  integer ticks = 0;
  integer wrap_ticks = -1;
  always @(posedge clk) begin
    if (rst_n && dut.song_en) begin
      ticks <= ticks + 1;
      if (dut.song_wrap && wrap_ticks < 0)
        wrap_ticks <= ticks + 1;
    end
  end

  integer rgb_err;
  integer mf;

  task advance_to;
    input integer target;
    begin
      ui_in[0] = 1'b0;
      while (ticks < target) @(negedge clk);
      ui_in[0] = 1'b1; // Freeze song + video while capturing frame
    end
  endtask

  task capture_frame;
    input [255:0] name;
    integer fd;
    integer x;
    integer y;
    integer rel;
    reg [7:0] uo_s;
    reg [7:0] px_byte;
    reg [511:0] fname;
    begin
      @(posedge clk);
      while (dut.vga_sync_i.vy != 10'd520 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end
      // vy==522 latches the half-frame and preloads row 0
      while (dut.vga_sync_i.vy != 10'd0 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end

      $sformat(fname, "test/out/%0s.raw", name);
      fd = $fopen(fname, "wb");
      if (fd == 0) begin
        $display("ERROR: failed to open %0s", name);
        $finish;
      end

      for (y = 0; y < 480; y = y + 1) begin
        for (x = 0; x < 640; x = x + 1) begin
          #1;
          uo_s = uo_out;
          if ((uo_s & 8'h77) != 8'h00 && (uo_s & 8'h77) != 8'h77)
            rgb_err = rgb_err + 1;
          px_byte = (uo_s[0] === 1'b1) ? 8'hFF : 8'h00;
          if (uo_s[0] !== 1'b0 && uo_s[0] !== 1'b1)
            rgb_err = rgb_err + 1;
          $fwrite(fd, "%c", px_byte);
          @(posedge clk);
        end
        repeat (160) @(posedge clk);
      end

      $fclose(fd);
      rel = (wrap_ticks >= 0) ? (ticks - wrap_ticks) : ticks;
      $fwrite(mf, "%0s %0d %0d\n", name, rel, dut.video_core_i.kf_song);
      $display("CAPTURED %0s at song_ticks=%0d (since reset/wrap %0d, kf_song=%0d)",
               name, ticks, rel, dut.video_core_i.kf_song);
    end
  endtask

  task cap_at;
    input integer target;
    input [255:0] name;
    begin
      advance_to(target);
      capture_frame(name);
    end
  endtask

  initial begin
    rgb_err = 0;
    mf = $fopen("test/out/manifest.txt", "w");
    rst_n = 1'b0;
    ui_in = 8'b0;
    repeat (10) @(posedge clk);
    rst_n = 1'b1;

    // Switch ticks: half-frame h starts at floor(h * 20067 / 2) - 300 (lead)
    cap_at(100,     "t0000100_h0");
    cap_at(9732,    "t0009732_h0_last");
    cap_at(9733,    "t0009733_h1_first");
    cap_at(19767,   "t0019767_h2_first");
    cap_at(29799,   "t0029799_h2_last");
    cap_at(29800,   "t0029800_h3_first");
    cap_at(168000,  "t0168000_014s");
    cap_at(348000,  "t0348000_029s");
    cap_at(571608,  "t0571608_h56_last");
    cap_at(571609,  "t0571609_h57_first");
    cap_at(581643,  "t0581643_h58_first");
    cap_at(720000,  "t0720000_060s");
    cap_at(1314088, "t1314088_h131_first");
    cap_at(1324121, "t1324121_h131_last");
    cap_at(1324122, "t1324122_h132_first");
    cap_at(1452000, "t1452000_121s");
    cap_at(2006400, "t2006400_h200_first");
    cap_at(2016433, "t2016433_h201_first");
    cap_at(2608410, "t2608410_h260_first");
    cap_at(2618442, "t2618442_h260_last");
    cap_at(2618443, "t2618443_h261_first");
    cap_at(2628000, "t2628000_219s");
    cap_at(`SONG_END_TICKS - 1, "t_end_last_tick");
    if (wrap_ticks >= 0) begin
      $display("ERROR: song wrapped before tick %0d", `SONG_END_TICKS - 1);
      rgb_err = rgb_err + 1;
    end
    cap_at(`SONG_END_TICKS, "w0000000_wrap");
    $display("SONG_WRAP at tick %0d", wrap_ticks);
    if (wrap_ticks != `SONG_END_TICKS) begin
      $display("ERROR: song wrapped at tick %0d, expected %0d", wrap_ticks, `SONG_END_TICKS);
      rgb_err = rgb_err + 1;
    end
    cap_at(wrap_ticks + 9732, "w0009732_h0_last");
    cap_at(wrap_ticks + 9733, "w0009733_h1_first");
    cap_at(wrap_ticks + 168000, "w0168000_014s");

    $fclose(mf);
    $display("TB_VIDEO: rgb_err=%0d", rgb_err);
    if (rgb_err == 0)
      $display("TB_VIDEO: DONE");
    else
      $display("TB_VIDEO: FAIL");
    $finish;
  end

endmodule

`default_nettype wire
