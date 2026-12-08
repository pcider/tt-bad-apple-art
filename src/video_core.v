/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine:
 * - Derives keyframe index directly from the 12 kHz song clock enable.
 * - Reads one coarse row at a time from video_rom into registered row buffers
 *   (row_cur, row_nb), keeping ROM timing isolated to a single clock period.
 * - Grey edges (hard_edges=0): signed-distance edge shapes (45-degree corner
 *   cuts) anti-aliased with the Tiny VGA PMOD's 4 grey levels, drawn at
 *   display time from the same two row buffers; no change to stored frames.
 * - Hard edges (hard_edges=1): the original symmetric 4-neighbor Scale2x/EPX
 *   corner rounding in pure black and white.
 * - Scales to 640x480 VGA with optional centered black borders.
 */

`default_nettype none

module video_core (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       song_en,
    input  wire       song_wrap,
    input  wire       hard_edges,
    input  wire [9:0] hx,
    input  wire [9:0] vy,
    input  wire       hsync_in,
    input  wire       vsync_in,
    input  wire       active_in,
    output reg  [1:0] px_out,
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

  // Effective coordinate and pixel-repeat counters. x_sub/y_sub count up on
  // half 0 and down on half 1, so they are the distance (u, w) of the pixel
  // from the outer edges of its Scale2x quadrant.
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

  wire x_sub_end = x_half ? (x_sub == 5'd0) : (x_sub == scale_m1);
  wire y_sub_end = y_half ? (y_sub == 5'd0) : (y_sub == scale_m1);

  wire [4:0] nx = x_half ? ((lx == w_lo_m1) ? lx : (lx + 5'd1))
                         : ((lx == 5'd0)    ? 5'd0 : (lx - 5'd1));

  wire [4:0] ly_next = (ly == h_lo_m1) ? ly : (ly + 5'd1);

  // Symmetric 4-neighbor Scale2x/EPX smoother reading only registered row buffers
  wire c_px  = row_cur[lx];
  wire h_nb  = row_cur[nx];
  wire v_nb  = row_nb[lx];
  wire d_nb  = row_nb[nx];
  wire smooth_px = ((h_nb == v_nb) && (h_nb == d_nb)) ? h_nb : c_px;

  // Grey edges: neighbour-difference pattern of the quadrant's 2x2 block
  //   111 corner      : 45-degree cut through the pixels at u + w = scale_m1,
  //                     3 px per grey step; those on-line pixels get the light
  //                     grey whatever c is, so cuts in neighbouring cells line up
  //   101 / 011 edge  : 2 px of the middle grey on each side of the cell edge
  //   110 saddle      : middle grey at the shared corner
  //   010 / 100       : the 45-degree cut of the odd neighbour ends at this
  //                     quadrant's inner corner; finish its grey ramp here
  //   else            : solid c
  // lc is the level of colour c (3 = full c); a black c shows 3 - lc.
  wire ch = h_nb ^ c_px;
  wire cv = v_nb ^ c_px;
  wire cd = d_nb ^ c_px;

  wire [5:0] q      = {1'b0, x_sub} + {1'b0, y_sub} + {5'd0, c_px};
  wire [5:0] q_mid  = {1'b0, scale_m1} + 6'd1;
  // spill: sp_a + ~c >= sp_b + scale_m1 - 1, written with 2-bit compares
  wire [4:0] sp_a  = cv ? x_sub : y_sub;
  wire [4:0] sp_b  = cv ? y_sub : x_sub;
  wire [4:0] sp_k  = sp_a - (scale_m1 - 5'd3);
  wire       spill = (sp_a >= scale_m1 - 5'd2) && (sp_b < 5'd3) &&
                     ({1'b0, sp_k[1:0]} > ({1'b0, sp_b[1:0]} + {2'b00, c_px}));
  wire [1:0] lc_diag = (q < q_mid - 6'd3) ? 2'd0 :
                       (q < q_mid)         ? 2'd1 :
                       (q < q_mid + 6'd3)  ? 2'd2 : 2'd3;
  wire [1:0] lc = (ch & cv & cd)   ? lc_diag :
                  (ch & ~cv & cd)  ? ((x_sub < 5'd2) ? 2'd2 : 2'd3) :
                  (~ch & cv & cd)  ? ((y_sub < 5'd2) ? 2'd2 : 2'd3) :
                  (ch & cv & ~cd)  ? (((x_sub | y_sub) == 5'd0) ? 2'd2 : 2'd3) :
                  ((cv ^ ch) & ~cd) ? (spill ? 2'd2 : 2'd3) : 2'd3;
  wire [1:0] grey_px = lc ^ {2{~c_px}};

  wire [1:0] vis_px = !in_vid    ? 2'b00 :
                      hard_edges ? {2{smooth_px}} : grey_px;

  always @(posedge clk) begin
    if (!rst_n) begin
      kf_tick   <= 16'd0;
      kf_song   <= 9'd0;
      rom_kf    <= 9'd0;
      rom_y     <= 5'd0;
      row_cur   <= 32'd0;
      row_nb    <= 32'd0;
      x_sub     <= 5'd0;
      eff_x     <= 6'd0;
      y_sub     <= 5'd0;
      eff_y     <= 6'd0;
      px_out    <= 2'b00;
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

      // 2. Horizontal effective coordinate counter (up on x_half=0, down on x_half=1)
      if ((hx == 10'd799) || (hx < x_off)) begin
        x_sub <= 5'd0;
        eff_x <= 6'd0;
      end else if (in_x) begin
        if (x_sub_end) begin
          eff_x <= eff_x + 6'd1;
        end else begin
          x_sub <= x_half ? (x_sub - 5'd1) : (x_sub + 5'd1);
        end
      end

      // 3. Vertical effective coordinate counter (up on y_half=0, down on y_half=1)
      if (hx == 10'd799) begin
        if (vy == 10'd524) begin
          y_sub <= 5'd0;
          eff_y <= 6'd0;
        end else if (in_y) begin
          if (y_sub_end) begin
            eff_y <= eff_y + 6'd1;
          end else begin
            y_sub <= y_half ? (y_sub - 5'd1) : (y_sub + 5'd1);
          end
        end
      end

      // 4. Registered ROM prefetch and row-buffer swap during blanking
      if ((vy == 10'd522) && (hx == 10'd0)) begin
        rom_kf <= kf_song & kf_mask;
        rom_y  <= 5'd0;
      end else if ((vy == 10'd522) && (hx == 10'd4)) begin
        row_cur <= rom_data & w_mask;
        row_nb  <= rom_data & w_mask;
      end else if (in_y && y_sub_end) begin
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
