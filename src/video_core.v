/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine:
 * - Cut-timed schedule: each segment shows one stored keyframe for a duration
 *   in 1/30 s moments (generated video_sched), locked to the 12 kHz song enable.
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
  wire [8:0]  n_seg_m1;
  wire        exact_moments;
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
      .n_seg_m1       (n_seg_m1),
      .exact_moments  (exact_moments),
      .w_lo_m1        (w_lo_m1),
      .h_lo_m1        (h_lo_m1),
      .w_mask         (w_mask),
      .scale_m1       (scale_m1),
      .x_off          (x_off),
      .x_end          (x_end),
      .y_off          (y_off),
      .y_end          (y_end)
  );

  // Song-locked cut-timed schedule (freezes whenever song_en is gated by pause).
  // Each segment lasts dur_m1 + 1 moments of 1/30 s and shows stored picture kf_song.
  // exact_moments = 1: a moment is 399 or 400 song ticks, the 12-bit phase accumulator
  // makes moment k start at song tick floor(k * 1258750 / 3147) exactly.
  // exact_moments = 0: plain 400-tick moments (the phase logic is optimised away).
  reg [8:0]  seg;
  wire [8:0] kf_song;
  wire [8:0] dur_m1;
  reg [8:0]  moment_tick;
  reg [8:0]  unit_tick;
  reg [11:0] phase;

  // Segment boundaries fire lead_ticks song ticks early: the vy 522 latch below shows
  // a change 0.1 to 16.8 ms (up to 201 ticks) late, so the new picture is on screen by
  // its moment.  The 400-tick prescaler drifts 104 ticks late over the song, so it
  // starts with a 350-tick lead (350 down to 246, inside the working 201..398 window).
  wire [8:0] lead_ticks = exact_moments ? 9'd300 : 9'd350;

  wire       moment_short = exact_moments && (phase < 12'd50);
  wire [8:0] moment_last  = moment_short ? 9'd398 : 9'd399;

  video_sched sched_i (
      .seg   (seg),
      .frame (kf_song),
      .dur_m1(dur_m1)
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
      seg         <= 9'd0;
      moment_tick <= lead_ticks;
      unit_tick   <= 9'd0;
      phase       <= 12'd0;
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
      // 1. Song-locked segment progression in 1/30 s moments
      if (song_wrap) begin
        seg         <= 9'd0;
        moment_tick <= lead_ticks;
        unit_tick   <= 9'd0;
        phase       <= 12'd0;
      end else if (song_en) begin
        if (moment_tick == moment_last) begin
          moment_tick <= 9'd0;
          phase <= moment_short ? (phase + 12'd3097) : (phase - 12'd50);
          if (unit_tick == dur_m1) begin
            unit_tick <= 9'd0;
            if (seg < n_seg_m1) begin
              seg <= seg + 9'd1;
            end
          end else begin
            unit_tick <= unit_tick + 9'd1;
          end
        end else begin
          moment_tick <= moment_tick + 9'd1;
        end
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
        rom_kf <= kf_song & kf_mask;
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
