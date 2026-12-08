/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Bad Apple!! song + video in gates for Tiny Tapeout GF180 (1x2 tile).
 * Single 25.175 MHz clock; 12 kHz song time base via clock enable (div 2098).
 *
 * Pinout:
 *   ui_in[0]   : pause (1 = freeze song and video; VGA sync continues)
 *   ui_in[1]   : hard edges (0 = grey anti-aliased edges, 1 = original black/white Scale2x)
 *   uo_out     : Tiny VGA PMOD {HSYNC, B0, G0, R0, VSYNC, B1, G1, R1}, grey = R = G = B
 *   uio_out[7] : 1-bit audio square wave (TT Audio PMOD convention)
 *   uio_out[6] : inverted audio (differential piezo/speaker)
 */

`default_nettype none

module tt_um_pcider_bad_apple_vga #(
    parameter [11:0] SONG_DIV_MAX = 12'd2097
) (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs (Tiny VGA PMOD)
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path (audio on [7:6])
    output wire [7:0] uio_oe,   // IOs: Enable path (1 = output)
    input  wire       ena,      // always 1 when the design is powered
    input  wire       clk,      // 25.175 MHz system / VGA pixel clock
    input  wire       rst_n     // active-low synchronous reset
);

  wire pause      = ui_in[0];
  wire hard_edges = ui_in[1];

  // Single-clock 12 kHz enable divider: 25,175,000 / 2098 = 11,999.523 Hz (-0.0040% error)
  reg [11:0] song_div;
  wire song_en = (~pause) && (song_div == SONG_DIV_MAX);

  always @(posedge clk) begin
    if (!rst_n) begin
      song_div <= 12'd0;
    end else if (!pause) begin
      if (song_div == SONG_DIV_MAX) begin
        song_div <= 12'd0;
      end else begin
        song_div <= song_div + 12'd1;
      end
    end
  end

  // Song player (shadow1229/tt03-bad-apple with clock enable)
  wire [7:0] player_out;
  wire       song_wrap;

  shadow1229_player player_i (
      .io_in    ({6'b0, ~rst_n, clk}),
      .ce       (song_en),
      .io_out   (player_out),
      .song_wrap(song_wrap)
  );

  // VGA 640x480 @ 60 Hz sync generator (never paused)
  wire [9:0] hx;
  wire [9:0] vy;
  wire       vga_hsync;
  wire       vga_vsync;
  wire       vga_active;

  vga_sync vga_sync_i (
      .clk   (clk),
      .rst_n (rst_n),
      .hx    (hx),
      .vy    (vy),
      .hsync (vga_hsync),
      .vsync (vga_vsync),
      .active(vga_active)
  );

  // Racing-the-beam video engine synchronized to song_en
  wire [1:0] px_out;
  wire       hsync_out;
  wire       vsync_out;

  video_core video_core_i (
      .clk      (clk),
      .rst_n    (rst_n),
      .song_en  (song_en),
      .song_wrap(song_wrap),
      .hard_edges(hard_edges),
      .hx       (hx),
      .vy       (vy),
      .hsync_in (vga_hsync),
      .vsync_in (vga_vsync),
      .active_in(vga_active),
      .px_out   (px_out),
      .hsync_out(hsync_out),
      .vsync_out(vsync_out)
  );

  // Tiny VGA PMOD: uo[0]=R1, [1]=G1, [2]=B1, [3]=VSYNC, [4]=R0, [5]=G0, [6]=B0, [7]=HSYNC
  // 2-bit grey level px_out: MSB on R1/G1/B1, LSB on R0/G0/B0
  assign uo_out  = {hsync_out, {3{px_out[0]}}, vsync_out, {3{px_out[1]}}};

  // Differential 1-bit audio on uio[7] (+) and uio[6] (-)
  assign uio_out = {player_out[0], ~player_out[0], 6'b000000};
  assign uio_oe  = 8'b1100_0000;

  wire _unused = &{ena, ui_in[7:2], uio_in, player_out[7:1], 1'b0};

endmodule

`default_nettype wire
