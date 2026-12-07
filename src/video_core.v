/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Strategy 5 racing-the-beam video engine, checkerboard interlace:
 * - The ROM holds half-frames: half-frame h keeps the coarse pixels with
 *   (x + y) % 2 == h % 2, 8 bits per 16-pixel row (bit k = pixel
 *   2k + ((h + y) & 1)).  The picture at half-frame h takes those pixels from
 *   half-frame h and the others from half-frame h - 1 (black for h = 0).
 * - Derives the half-frame index from the 12 kHz song clock enable: half-frame
 *   h starts at song tick floor(h * ticks_per_kf / 2) (even halves last
 *   ticks_even_m1 + 1 ticks, odd halves ticks_odd_m1 + 1), and every switch
 *   fires lead_ticks early: the index is latched once per VGA frame at
 *   vy == 522, which shows a change 0.1 to 16.8 ms after it happens, so with
 *   the lead the new picture is on screen before its boundary tick.
 * - Each needed coarse row is read twice in blanking, from half-frames h and
 *   h - 1 (rom_kf steps down and back up by one; the ROM stores half-frames
 *   2k and 2k + 1 merged in one 16-bit row at address {k, y}, see
 *   tools/gen_video_rom.py), and each read fills the pixels of its own parity in the registered row buffers (row_cur, row_nb),
 *   keeping ROM timing isolated to a single clock period.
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
  wire [15:0] ticks_even_m1;
  wire [15:0] ticks_odd_m1;
  wire [15:0] lead_ticks;
  wire [4:0]  w_lo_m1;
  wire [4:0]  h_lo_m1;
  wire [4:0]  scale_m1;
  wire [9:0]  x_off;
  wire [9:0]  x_end;
  wire [9:0]  y_off;
  wire [9:0]  y_end;

  video_rom_cfg cfg_i (
      .n_kf_m1      (n_kf_m1),
      .ticks_even_m1(ticks_even_m1),
      .ticks_odd_m1 (ticks_odd_m1),
      .lead_ticks   (lead_ticks),
      .w_lo_m1      (w_lo_m1),
      .h_lo_m1      (h_lo_m1),
      .scale_m1     (scale_m1),
      .x_off        (x_off),
      .x_end        (x_end),
      .y_off        (y_off),
      .y_end        (y_end)
  );

  // Song-locked video time base (freezes whenever song_en is gated by pause)
  // (half-frames are under 2^14 ticks long; tools/gen_video_rom.py checks)
  reg [13:0] kf_tick;
  reg [8:0]  kf_song;
  wire [13:0] half_m1 = kf_song[0] ? ticks_odd_m1[13:0] : ticks_even_m1[13:0];

  // Half-frame address: kf_song latched once per VGA frame during vertical
  // blank, then stepped to h - 1 and back for the second read of each row
  reg [8:0]  rom_kf;
  reg [4:0]  rom_y;
  wire [15:0] rom_data;

  video_rom rom_i (
      .kf (rom_kf),
      .y  (rom_y),
      .row(rom_data)
  );

  // rom_data is a 16-pixel row whose pixels of parity rom_kf[0] ^ rom_y[0]
  // belong to half-frame rom_kf; a read fills only those.  h - 1 of h = 0
  // wraps to 511, which the generated ROM holds as black
  wire        rd_par  = rom_kf[0] ^ rom_y[0];
  // rom_kf steps down to h - 1 after the first read of a row (hx 4 at vy 522
  // and hx 690) and back up to h before the next row (hx 680)
  wire        kf_up   = hx[3];
  wire [8:0]  rom_kf_step = rom_kf + {{8{~kf_up}}, 1'b1};
  wire [15:0] ld_mask = rd_par ? 16'haaaa : 16'h5555;

  // Registered coarse row buffers
  reg [15:0] row_cur;
  reg [15:0] row_nb;
  wire [15:0] nb_ld  = (row_nb & ~ld_mask) | (rom_data & ld_mask);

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
  wire c_px  = row_cur[lx[3:0]];
  wire h_nb  = row_cur[nx[3:0]];
  wire v_nb  = row_nb[lx[3:0]];
  wire d_nb  = row_nb[nx[3:0]];
  wire smooth_px = ((h_nb == v_nb) && (h_nb == d_nb)) ? h_nb : c_px;
  wire vis_px    = in_vid ? smooth_px : 1'b0;

  always @(posedge clk) begin
    if (!rst_n) begin
      kf_tick   <= lead_ticks[13:0];
      kf_song   <= 9'd0;
      rom_kf    <= 9'd0;
      rom_y     <= 5'd0;
      row_cur   <= 16'd0;
      row_nb    <= 16'd0;
      x_sub     <= 5'd0;
      eff_x     <= 6'd0;
      y_sub     <= 5'd0;
      eff_y     <= 6'd0;
      px_out    <= 1'b0;
      hsync_out <= 1'b1;
      vsync_out <= 1'b1;
    end else begin
      // 1. Song-locked half-frame progression (switches fire lead_ticks early)
      if (song_wrap) begin
        kf_tick <= lead_ticks[13:0];
        kf_song <= 9'd0;
      end else if (song_en) begin
        if (kf_tick == half_m1) begin
          kf_tick <= 14'd0;
          if (kf_song < n_kf_m1) begin
            kf_song <= kf_song + 9'd1;
          end
        end else begin
          kf_tick <= kf_tick + 14'd1;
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

      // 4. Registered ROM reads (h, then h - 1) and row-buffer swap during blanking
      if ((vy == 10'd522) && (hx == 10'd0)) begin
        rom_kf <= kf_song;
        rom_y  <= 5'd0;
      end else if ((vy == 10'd522) && (hx == 10'd4)) begin
        row_nb <= nb_ld;
        rom_kf <= rom_kf_step;
      end else if ((vy == 10'd522) && (hx == 10'd8)) begin
        row_nb <= nb_ld;
      end else if ((vy == 10'd522) && (hx == 10'd12)) begin
        row_cur <= row_nb;
      end else if (in_y && (y_sub == scale_m1)) begin
        if (!y_half) begin
          if (hx == 10'd680) begin
            rom_y  <= ly_next;
            rom_kf <= rom_kf_step;
          end else if (hx == 10'd690) begin
            row_nb <= nb_ld;
            rom_kf <= rom_kf_step;
          end else if (hx == 10'd700) begin
            row_nb <= nb_ld;
          end
        end else begin
          if (hx == 10'd700) begin
            row_cur <= row_nb;
            row_nb  <= row_cur;
          end
        end
      end

      // 5. Registered VGA outputs (1-cycle aligned with sync)
      px_out    <= vis_px;
      hsync_out <= hsync_in;
      vsync_out <= vsync_in;
    end
  end

  wire _unused = &{lx[4], nx[4], ticks_even_m1[15:14], ticks_odd_m1[15:14], lead_ticks[15:14], 1'b0};

endmodule

`default_nettype wire
