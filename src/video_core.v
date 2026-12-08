/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine:
 * - Derives keyframe index directly from the 12 kHz song clock enable.
 * - Hero inserts (video_hero): extra stored pictures shown between two
 *   switch points of the same keyframe time base, then the regular keyframe
 *   returns; the regular keyframes and their cadence are unchanged.
 * - Reads one coarse row at a time from video_rom into registered row buffers
 *   (row_cur, row_nb), keeping ROM timing isolated to a single clock period.
 * - Applies symmetric 4-neighbor Scale2x/EPX corner rounding and scales to
 *   640x480 VGA with optional centered black borders.
 */

`default_nettype none

module video_core (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       song_en,
    input  wire       song_wrap,
    input  wire [9:0] hx,
    input  wire [9:0] vy,
    input  wire       hsync_in,
    input  wire       vsync_in,
    input  wire       active_in,
    output reg        px_out,
    output reg        hsync_out,
    output reg        vsync_out
);

  // Parameters exported as constant wires by the generated video_rom.v
  wire [8:0]  n_kf_m1;
  wire [8:0]  kf_mask;
  wire [15:0] ticks_per_kf_m1;
  wire [4:0]  w_lo_m1;
  wire [4:0]  h_lo_m1;
  wire [31:0] w_mask;
  wire [4:0]  scale_m1;
  wire [9:0]  x_off;
  wire [9:0]  x_end;
  wire [9:0]  y_off;
  wire [9:0]  y_end;

  video_rom_cfg cfg_i (
      .n_kf_m1        (n_kf_m1),
      .kf_mask        (kf_mask),
      .ticks_per_kf_m1(ticks_per_kf_m1),
      .w_lo_m1        (w_lo_m1),
      .h_lo_m1        (h_lo_m1),
      .w_mask         (w_mask),
      .scale_m1       (scale_m1),
      .x_off          (x_off),
      .x_end          (x_end),
      .y_off          (y_off),
      .y_end          (y_end)
  );

  // Song-locked video time base (freezes whenever song_en is gated by pause)
  reg [15:0] kf_tick;
  reg [8:0]  kf_song;

  // Hero inserts: at most one per regular keyframe.  video_hero gives the current
  // keyframe's start and end 256-tick blocks; hero_on turns on when kf_tick enters the
  // start block, off at the end block, and is cleared at every keyframe boundary.
  // Blocks are chosen between two vy 522 latches, so every VGA frame shows the
  // scheduled picture.  The hero of keyframe k is stored at ROM index 256 + k.
  reg        hero_on;
  wire       hero_match;
  wire [8:0] hero_kf;

  video_hero hero_i (
      .kf     (kf_song),
      .tick   (kf_tick),
      .on     (hero_on),
      .match  (hero_match),
      .hero_kf(hero_kf)
  );

  // Tear-free keyframe index latched once per VGA frame during vertical blank
  reg [8:0]  rom_kf;
  reg [4:0]  rom_y;
  wire [31:0] rom_data;

  video_rom rom_i (
      .kf (rom_kf),
      .y  (rom_y),
      .row(rom_data)
  );

  // Registered coarse row buffers (unused high bits optimized away by synthesis)
  reg [31:0] row_cur;
  reg [31:0] row_nb;

  // Effective coordinate and pixel-repeat counters
  reg [4:0] x_sub;
  reg [5:0] eff_x;
  reg [4:0] y_sub;
  reg [5:0] eff_y;

  wire in_x   = (hx >= x_off) && (hx < x_end);
  wire in_y   = (vy >= y_off) && (vy < y_end);
  wire in_vid = active_in && in_x && in_y;

  wire [4:0] lx     = eff_x[5:1];
  wire       x_half = eff_x[0];
  wire [4:0] ly     = eff_y[5:1];
  wire       y_half = eff_y[0];

  wire [4:0] nx = x_half ? ((lx == w_lo_m1) ? lx : (lx + 5'd1))
                         : ((lx == 5'd0)    ? 5'd0 : (lx - 5'd1));

  wire [4:0] ly_next = (ly == h_lo_m1) ? ly : (ly + 5'd1);

  // Symmetric 4-neighbor Scale2x/EPX smoother reading only registered row buffers
  wire c_px  = row_cur[lx];
  wire h_nb  = row_cur[nx];
  wire v_nb  = row_nb[lx];
  wire d_nb  = row_nb[nx];
  wire smooth_px = ((h_nb == v_nb) && (h_nb == d_nb)) ? h_nb : c_px;
  wire vis_px    = in_vid ? smooth_px : 1'b0;

  always @(posedge clk) begin
    if (!rst_n) begin
      kf_tick   <= 16'd0;
      kf_song   <= 9'd0;
      hero_on   <= 1'b0;
      rom_kf    <= 9'd0;
      rom_y     <= 5'd0;
      row_cur   <= 32'd0;
      row_nb    <= 32'd0;
      x_sub     <= 5'd0;
      eff_x     <= 6'd0;
      y_sub     <= 5'd0;
      eff_y     <= 6'd0;
      px_out    <= 1'b0;
      hsync_out <= 1'b1;
      vsync_out <= 1'b1;
    end else begin
      // 1. Song-locked keyframe progression
      if (song_wrap) begin
        kf_tick <= 16'd0;
        kf_song <= 9'd0;
      end else if (song_en) begin
        if (kf_tick == ticks_per_kf_m1) begin
          kf_tick <= 16'd0;
          if (kf_song < n_kf_m1) begin
            kf_song <= (kf_song + 9'd1) & kf_mask;
          end
        end else begin
          kf_tick <= kf_tick + 16'd1;
        end
      end

      // 1b. Hero insert switching on the same time base
      if (song_wrap || (song_en && (kf_tick == ticks_per_kf_m1))) begin
        hero_on <= 1'b0;
      end else if (hero_match) begin
        hero_on <= ~hero_on;
      end

      // 2. Horizontal effective coordinate counter
      if ((hx == 10'd799) || (hx < x_off)) begin
        x_sub <= 5'd0;
        eff_x <= 6'd0;
      end else if (in_x) begin
        if (x_sub == scale_m1) begin
          x_sub <= 5'd0;
          eff_x <= eff_x + 6'd1;
        end else begin
          x_sub <= x_sub + 5'd1;
        end
      end

      // 3. Vertical effective coordinate counter
      if (hx == 10'd799) begin
        if (vy == 10'd524) begin
          y_sub <= 5'd0;
          eff_y <= 6'd0;
        end else if (in_y) begin
          if (y_sub == scale_m1) begin
            y_sub <= 5'd0;
            eff_y <= eff_y + 6'd1;
          end else begin
            y_sub <= y_sub + 5'd1;
          end
        end
      end

      // 4. Registered ROM prefetch and row-buffer swap during blanking
      if ((vy == 10'd522) && (hx == 10'd0)) begin
        rom_kf <= hero_on ? hero_kf : (kf_song & kf_mask);
        rom_y  <= 5'd0;
      end else if ((vy == 10'd522) && (hx == 10'd4)) begin
        row_cur <= rom_data & w_mask;
        row_nb  <= rom_data & w_mask;
      end else if (in_y && (y_sub == scale_m1)) begin
        if (!y_half) begin
          if (hx == 10'd680) begin
            rom_y <= ly_next;
          end else if (hx == 10'd700) begin
            row_nb <= rom_data & w_mask;
          end
        end else begin
          if (hx == 10'd700) begin
            row_cur <= row_nb & w_mask;
            row_nb  <= row_cur & w_mask;
          end
        end
      end

      // 5. Registered VGA outputs (1-cycle aligned with sync)
      px_out    <= vis_px;
      hsync_out <= hsync_in;
      vsync_out <= vsync_in;
    end
  end

endmodule

`default_nettype wire
