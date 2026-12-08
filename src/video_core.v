/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine with a per-frame duration schedule:
 * - The generated video_rom.v carries a video_sched table, one duration per
 *   frame in 1/30 s units (400 song ticks per unit), plus a 16x12 row ROM.
 * - kf_tick counts 0..399 within a unit, unit_tick counts elapsed units in
 *   the current frame, so short 1/30 s frames and long holds are both exact.
 * - Tear-free keyframe latching once per VGA frame during vertical blank,
 *   pause freezes both counters.
 * - Reads one coarse row at a time into registered row buffers and applies
 *   symmetric 4-neighbour Scale2x/EPX corner rounding.
 */

`default_nettype none

module video_core #(
    // 1 = gate the ROM address with vsync_in (af18bc2). rom_data is never
    // sampled during vsync, so this only turns the address into internal nets.
    parameter GATE_VSYNC = 1
) (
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
  wire [4:0]  w_lo_m1;
  wire [4:0]  h_lo_m1;
  wire [31:0] w_mask;
  wire [4:0]  scale_m1;
  wire [9:0]  x_off;
  wire [9:0]  x_end;
  wire [9:0]  y_off;
  wire [9:0]  y_end;
  wire [9:0]  dur_m1;

  video_rom_cfg cfg_i (
      .n_kf_m1  (n_kf_m1),
      .kf_mask  (kf_mask),
      .w_lo_m1  (w_lo_m1),
      .h_lo_m1  (h_lo_m1),
      .w_mask   (w_mask),
      .scale_m1 (scale_m1),
      .x_off    (x_off),
      .x_end    (x_end),
      .y_off    (y_off),
      .y_end    (y_end)
  );

  // Song-locked video time base (freezes whenever song_en is gated by pause).
  // A frame lasts (dur_m1 + 1) * 400 song ticks.
  reg [8:0]  kf_tick;   // 0..399 ticks inside a 1/30 s unit
  reg [9:0]  unit_tick; // 0..dur_m1 units inside the current frame
  reg [8:0]  kf_song;

  video_sched sched_i (
      .kf    (kf_song),
      .dur_m1(dur_m1)
  );

  // Tear-free keyframe index latched once per VGA frame during vertical blank
  reg [8:0]  rom_kf;
  reg [4:0]  rom_y;
  wire [31:0] rom_data;

  wire rom_gate = GATE_VSYNC ? vsync_in : 1'b1;

  video_rom rom_i (
      .kf (rom_kf & {9{rom_gate}}),
      .y  (rom_y & {5{rom_gate}}),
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
      kf_tick   <= 9'd0;
      unit_tick <= 10'd0;
      kf_song   <= 9'd0;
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
      // 1. Song-locked keyframe progression, one scheduled duration per frame
      if (song_wrap) begin
        kf_tick   <= 9'd0;
        unit_tick <= 10'd0;
        kf_song   <= 9'd0;
      end else if (song_en) begin
        if (kf_tick == 9'd399) begin
          kf_tick <= 9'd0;
          if (unit_tick == dur_m1) begin
            unit_tick <= 10'd0;
            if (kf_song < n_kf_m1) begin
              kf_song <= (kf_song + 9'd1) & kf_mask;
            end
          end else begin
            unit_tick <= unit_tick + 10'd1;
          end
        end else begin
          kf_tick <= kf_tick + 9'd1;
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
