/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine:
 * - Derives keyframe index directly from the 12 kHz song clock enable.
 * - Reads one coarse row at a time from video_rom into registered row buffers
 *   (row_cur, row_nb), keeping ROM timing isolated to a single clock period.
 * - Applies symmetric 4-neighbor Scale2x/EPX corner rounding (hard_edges=1) or
 *   multiplier-free signed-distance edge smoothing with 2x2 temporally inverted
 *   Bayer ordered dithering to 2-bit greyscale (hard_edges=0), scaling to
 *   640x480 VGA with optional centered black borders.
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
  wire [9:0]  n_kf_m1;
  wire [9:0]  kf_mask;
  wire [15:0] ticks_per_kf_m1;
  wire [15:0] tick_mask;
  wire [9:0]  init_kf;
  wire [15:0] init_tick;
  wire        clip_loop;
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
      .tick_mask      (tick_mask),
      .init_kf        (init_kf),
      .init_tick      (init_tick),
      .clip_loop      (clip_loop),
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
  reg [9:0]  kf_song;

  // Tear-free keyframe index latched once per VGA frame during vertical blank
  reg [9:0]  rom_kf;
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

  // Effective coordinate and symmetric up/down pixel-repeat counters:
  // x_sub/y_sub count 0..scale_m1 on half=0 and scale_m1..0 on half=1, so they
  // directly give distances (u, v) from the outer coarse-pixel boundaries.
  reg [4:0] x_sub;
  reg [5:0] eff_x;
  reg [4:0] y_sub;
  reg [5:0] eff_y;
  reg       frame_odd;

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

  // 4-neighbor coarse pixels from registered row buffers
  wire c_px  = row_cur[lx];
  wire h_nb  = row_cur[nx];
  wire v_nb  = row_nb[lx];
  wire d_nb  = row_nb[nx];

  // Hard mode (ui[1]=1): original symmetric 4-neighbor Scale2x/EPX
  wire hard_px = ((h_nb == v_nb) && (h_nb == d_nb)) ? h_nb : c_px;

  // Smooth mode (ui[1]=0): multiplier-free piecewise-linear SDF + 2x2 Bayer dither.
  // Polarity-normalized neighbor difference bits {ch, cv, cd}:
  //   111 (45-deg corner): diagonal u + v = scale_m1, ramp over [scale_m1-3 .. scale_m1+3]
  //   101 (vertical edge): ramp over u in 0..2 -> grey 7, 9, 11, else 12
  //   011 (horiz. edge)  : ramp over v in 0..2 -> grey 7, 9, 11, else 12
  //   110 (checkerboard) : ramp over u+v in 0..2 -> grey 7, 9, 11, else 12
  //   other              : solid c_px (grey 12)
  wire ch = h_nb ^ c_px;
  wire cv = v_nb ^ c_px;
  wire cd = d_nb ^ c_px;

  wire is_111 = ch & cv & cd;
  wire is_110 = ch & cv & (~cd);
  wire is_101 = ch & (~cv) & cd;
  wire is_011 = (~ch) & cv & cd;

  wire [5:0] sum_uv   = {1'b0, x_sub} + {1'b0, y_sub};
  wire [5:0] diag_off = {1'b0, scale_m1} - 6'd3;
  wire [5:0] diag_d   = sum_uv - diag_off;
  wire [3:0] l_diag   = (sum_uv < diag_off) ? 4'd0 :
                        (sum_uv >= (diag_off + 6'd6)) ? 4'd12 : {diag_d[2:0], 1'b0};

  wire [1:0] ed = is_101 ? ((|x_sub[4:2]) ? 2'd3 : x_sub[1:0]) :
                  is_011 ? ((|y_sub[4:2]) ? 2'd3 : y_sub[1:0]) :
                  is_110 ? ((|sum_uv[5:2]) ? 2'd3 : sum_uv[1:0]) : 2'd3;
  wire [3:0] l_edge = (ed == 2'd0) ? 4'd7 :
                      (ed == 2'd1) ? 4'd9 :
                      (ed == 2'd2) ? 4'd11 : 4'd12;

  wire [3:0] l_c = is_111 ? l_diag : l_edge;

  // 2x2 Bayer matrix [0,2; 3,1], full frame-parity inversion (t -> 3 - t = ~t).
  // For c_px=0, use identity ((12 - l_c) + t) >> 2 == ~((l_c + ~t) >> 2).
  wire       inv_b     = frame_odd ^ (~c_px);
  wire [1:0] bayer_eff = {hx[0] ^ vy[0] ^ inv_b, vy[0] ^ inv_b};
  wire [3:0] dith_sum  = l_c + {2'b00, bayer_eff};
  wire [1:0] smooth_2b = dith_sum[3:2] ^ {2{~c_px}};

  wire [1:0] vis_px = in_vid ? (hard_edges ? {2{hard_px}} : smooth_2b) : 2'b00;

  always @(posedge clk) begin
    if (!rst_n) begin
      kf_tick   <= init_tick;
      kf_song   <= init_kf;
      rom_kf    <= init_kf;
      rom_y     <= 5'd0;
      row_cur   <= 32'd0;
      row_nb    <= 32'd0;
      x_sub     <= 5'd0;
      eff_x     <= 6'd0;
      y_sub     <= 5'd0;
      eff_y     <= 6'd0;
      frame_odd <= 1'b0;
      px_out    <= 2'b00;
      hsync_out <= 1'b1;
      vsync_out <= 1'b1;
    end else begin
      // 1. Song-locked keyframe progression (clamps in full-song mode, wraps in clip mode)
      if (song_wrap) begin
        kf_tick <= init_tick;
        kf_song <= init_kf;
      end else if (song_en) begin
        if (kf_tick == ticks_per_kf_m1) begin
          kf_tick <= 16'd0;
          if (kf_song == n_kf_m1) begin
            if (clip_loop) begin
              kf_song <= 10'd0;
            end
          end else begin
            kf_song <= (kf_song + 10'd1) & kf_mask;
          end
        end else begin
          kf_tick <= (kf_tick + 16'd1) & tick_mask;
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

      // 4. Registered ROM prefetch, row-buffer swap, and frame-parity toggle during blanking
      if ((vy == 10'd522) && (hx == 10'd0)) begin
        rom_kf    <= kf_song & kf_mask;
        rom_y     <= 5'd0;
        frame_odd <= ~frame_odd;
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
