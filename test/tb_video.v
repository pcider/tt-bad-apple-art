`default_nettype none
`timescale 1ns / 1ps

// Video verification testbench for the cut-timed keyframe schedule (Scale2x picture).
// SONG_DIV_MAX=0 makes one clock equal one 12 kHz song tick.  test/make_cases.py
// writes test/out/cases.txt ("ticks expected_seg expected_frame"); the bench
// advances to each tick, pauses, waits for vertical blanking so the tear-free
// latches have taken the frozen segment, and dumps a 640x480 active frame to
// test/out/.  It also records the segment and frame the RTL reached.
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
  integer mism;
  integer cfd;
  integer rfd;
  integer ofd;
  integer r;
  integer target;
  integer exp_seg;
  integer exp_frame;
  reg [255:0] fname;

  task advance_song_ticks;
    input integer target_ticks;
    begin
      ui_in[0] = 1'b0;
      while (cur_ticks < target_ticks) begin
        @(posedge clk);
        cur_ticks = cur_ticks + 1;
      end
      ui_in[0] = 1'b1; // freeze song + video while capturing
    end
  endtask

  task capture_frame;
    input [255:0] fname_in;
    integer x;
    integer y;
    reg [7:0] uo_s;
    reg [7:0] px_byte;
    begin
      @(posedge clk);
      while (dut.vga_sync_i.vy != 10'd520 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end
      while (dut.vga_sync_i.vy != 10'd0 || dut.vga_sync_i.hx != 10'd0) begin
        @(posedge clk);
      end

      rfd = $fopen(fname_in, "wb");
      if (rfd == 0) begin
        $display("ERROR: failed to open %0s", fname_in);
        $finish;
      end

      for (y = 0; y < 480; y = y + 1) begin
        for (x = 0; x < 640; x = x + 1) begin
          #1;
          uo_s = uo_out;
          if ((uo_s & 8'h77) != 8'h00 && (uo_s & 8'h77) != 8'h77)
            rgb_err = rgb_err + 1;
          px_byte = uo_s[0] ? 8'hFF : 8'h00;
          $fwrite(rfd, "%c", px_byte);
          @(posedge clk);
        end
        repeat (160) @(posedge clk);
      end
      $fclose(rfd);
    end
  endtask

  initial begin
    cur_ticks = 0;
    rgb_err = 0;
    mism = 0;
    rst_n = 1'b0;
    ui_in = 8'b0;
    repeat (10) @(posedge clk);
    rst_n = 1'b1;

    cfd = $fopen("test/out/cases.txt", "r");
    if (cfd == 0) begin
      $display("ERROR: missing test/out/cases.txt (run test/make_cases.py)");
      $finish;
    end
    ofd = $fopen("test/out/observed.txt", "w");
    if (ofd == 0) begin
      $display("ERROR: cannot write test/out/observed.txt");
      $finish;
    end

    r = $fscanf(cfd, "%d %d %d\n", target, exp_seg, exp_frame);
    while (r == 3) begin
      advance_song_ticks(target);
      $sformat(fname, "test/out/t%0d.raw", target);
      capture_frame(fname);
      $display("CAPTURED t%0d seg=%0d frame=%0d rom_kf=%0d expected_seg=%0d expected_frame=%0d",
               target, dut.video_core_i.seg, dut.video_core_i.kf_song,
               dut.video_core_i.rom_kf, exp_seg, exp_frame);
      $fwrite(ofd, "%0d %0d %0d %0d\n", target, dut.video_core_i.seg,
              dut.video_core_i.kf_song, dut.video_core_i.rom_kf);
      if (dut.video_core_i.seg !== exp_seg[8:0]) begin
        mism = mism + 1;
        $display("SEG_MISMATCH t%0d got %0d expected %0d", target,
                 dut.video_core_i.seg, exp_seg);
      end
      if (dut.video_core_i.kf_song !== exp_frame[8:0]) begin
        mism = mism + 1;
        $display("FRAME_MISMATCH t%0d got %0d expected %0d", target,
                 dut.video_core_i.kf_song, exp_frame);
      end
      if (dut.video_core_i.rom_kf !== exp_frame[8:0]) begin
        mism = mism + 1;
        $display("LATCH_MISMATCH t%0d got %0d expected %0d", target,
                 dut.video_core_i.rom_kf, exp_frame);
      end
      r = $fscanf(cfd, "%d %d %d\n", target, exp_seg, exp_frame);
    end
    $fclose(cfd);
    $fclose(ofd);

    $display("TB_VIDEO: rgb_err=%0d mismatches=%0d", rgb_err, mism);
    if (rgb_err == 0 && mism == 0)
      $display("TB_VIDEO: DONE");
    else
      $display("TB_VIDEO: FAIL");
    $finish;
  end

endmodule

`default_nettype wire
