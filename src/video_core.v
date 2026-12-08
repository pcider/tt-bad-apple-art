/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Racing-the-beam video engine for the segment-scheduled Bad Apple ROM:
 * - schedule_rom maps a segment index to a stored frame id and a duration in
 *   1/30 s moments.  tools/gen_seg_rom.py sizes the frame id, segment index
 *   and duration from the data and writes them into the generated localparams
 *   below, so any number of stored frames and segments fits.
 * - A moment is 400 ticks of the 12 kHz song enable on average.  The real
 *   enable is 25,175,000 / 2098 Hz, so the start tick of moment k is
 *   floor(k * 1258750 / 3147).  A 12-bit phase accumulator shortens a moment
 *   by one tick whenever 50/3147 wraps, which reproduces that boundary
 *   exactly instead of drifting one moment behind over 219 s.
 * - The segment index and the frame id it points at are latched into the
 *   picture path once per VGA frame during vertical blanking, so a segment
 *   change never tears the visible frame.  That latch shows a change 0.1 to
 *   16.8 ms after it happens, so every segment boundary fires LEAD_TICKS
 *   (300 ticks, 25.0 ms) before its moment boundary: moment_tick starts at
 *   LEAD_TICKS after reset and song wrap.  The new picture then reaches the
 *   screen 8.2 to 24.9 ms before the boundary moment, inside the moment
 *   before it, so the picture on screen at t = k/30 s is the scheduled one
 *   for every moment k.
 * - video_rom stores the frames as twelve 16-bit rows and is read one row per
 *   scanline into a registered row buffer.  The output is plain 16x12 blocks
 *   of 40x40 pixels: no Scale2x and no second row buffer.
 * - Every counter is gated by song_en, so pause freezes song and video
 *   together while VGA sync keeps running.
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

  // BEGIN generated widths (tools/gen_seg_rom.py)
  localparam integer FRAME_BITS = 6;   // stored frames: 56
  localparam integer SEG_BITS   = 8;   // segments: 237
  localparam integer DUR_BITS   = 8;   // longest segment: 242 moments
  // END generated widths

  // Geometry constants exported by the generated video_rom.v
  wire [SEG_BITS-1:0] n_seg_m1;
  wire [4:0]  w_lo_m1;
  wire [4:0]  h_lo_m1;
  wire [15:0] w_mask;
  wire [5:0]  scale_m1;
  wire [9:0]  x_off;
  wire [9:0]  x_end;
  wire [9:0]  y_off;
  wire [9:0]  y_end;

  video_rom_cfg cfg_i (
      .n_seg_m1(n_seg_m1),
      .w_lo_m1 (w_lo_m1),
      .h_lo_m1 (h_lo_m1),
      .w_mask  (w_mask),
      .scale_m1(scale_m1),
      .x_off   (x_off),
      .x_end   (x_end),
      .y_off   (y_off),
      .y_end   (y_end)
  );

  // Segment schedule: current segment, its frame id and its duration in moments
  reg  [SEG_BITS-1:0]   seg;
  wire [FRAME_BITS-1:0] sched_frame;
  wire [DUR_BITS-1:0]   sched_dur;

  schedule_rom sched_i (
      .seg     (seg),
      .frame_id(sched_frame),
      .dur     (sched_dur)
  );

  reg [FRAME_BITS-1:0] cur_frame;
  reg [DUR_BITS-1:0]   cur_dur_m1;
  reg       sched_load;

  // Song-locked video time base.  A moment is 399 or 400 song ticks; the
  // phase accumulator reproduces floor(k * 1258750 / 3147) exactly.
  reg [8:0]  moment_tick;
  reg [DUR_BITS-1:0] unit_tick;
  reg [11:0] phase;

  // Segment boundaries fire this many song ticks early (see header)
  localparam [8:0] LEAD_TICKS = 9'd300;

  wire moment_short = (phase < 12'd50);
  wire [8:0] moment_last = moment_short ? 9'd398 : 9'd399;

  // Tear-free frame latch and registered row buffer
  reg [FRAME_BITS-1:0] rom_kf;
  reg [3:0]  rom_y;
  wire [15:0] rom_data;

  video_rom rom_i (
      .frame(rom_kf),
      .row  (rom_y),
      .data (rom_data)
  );

  reg [15:0] row_cur;

  // Plain block counters: 40 pixels per coarse column, 40 lines per row
  reg [5:0] x_sub;
  reg [3:0] x_lo;
  reg [5:0] y_sub;
  reg [3:0] y_lo;

  wire in_x   = (hx >= x_off) && (hx < x_end);
  wire in_y   = (vy >= y_off) && (vy < y_end);
  wire in_vid = active_in && in_x && in_y;

  // Row to preload during the current line.  The next line is blank above the
  // active area; vy == 524 preloads row 0 of the frame just latched.
  wire [3:0] pref_row = (vy == 10'd524) ? 4'd0 :
                        ((vy < 10'd479) && (y_sub == 6'd39)) ? (y_lo + 4'd1) :
                        y_lo;

  wire vis_px = in_vid ? row_cur[x_lo] : 1'b0;

  always @(posedge clk) begin
    if (!rst_n) begin
      seg        <= {SEG_BITS{1'b0}};
      sched_load <= 1'b1;
      cur_frame  <= {FRAME_BITS{1'b0}};
      cur_dur_m1 <= {DUR_BITS{1'b0}};
      moment_tick <= LEAD_TICKS;
      unit_tick   <= {DUR_BITS{1'b0}};
      phase       <= 12'd0;
      rom_kf      <= sched_frame;  // seg is 0 in reset: VGA frame 0 shows segment 0
      rom_y       <= 4'd0;
      row_cur     <= 16'd0;
      x_sub       <= 6'd0;
      x_lo        <= 4'd0;
      y_sub       <= 6'd0;
      y_lo        <= 4'd0;
      px_out      <= 1'b0;
      hsync_out   <= 1'b1;
      vsync_out   <= 1'b1;
    end else begin
      // 1. Load the schedule entry for the segment selected last cycle.
      // The one-cycle lookup delay is far shorter than a VGA frame and the
      // picture path only samples cur_frame during vertical blanking.
      if (sched_load) begin
        cur_frame  <= sched_frame;
        cur_dur_m1 <= sched_dur - {{(DUR_BITS-1){1'b0}}, 1'b1};
        sched_load <= 1'b0;
      end

      // 2. Song-locked segment progression
      if (song_wrap) begin
        seg         <= {SEG_BITS{1'b0}};
        sched_load  <= 1'b1;
        moment_tick <= LEAD_TICKS;
        unit_tick   <= {DUR_BITS{1'b0}};
        phase       <= 12'd0;
      end else if (song_en) begin
        if (moment_tick == moment_last) begin
          moment_tick <= 9'd0;
          phase <= moment_short ? (phase + 12'd3097) : (phase - 12'd50);
          if (unit_tick == cur_dur_m1) begin
            unit_tick <= {DUR_BITS{1'b0}};
            if (seg < n_seg_m1) begin
              seg        <= seg + {{(SEG_BITS-1){1'b0}}, 1'b1};
              sched_load <= 1'b1;
            end
          end else begin
            unit_tick <= unit_tick + {{(DUR_BITS-1){1'b0}}, 1'b1};
          end
        end else begin
          moment_tick <= moment_tick + 9'd1;
        end
      end

      // 3. Horizontal block counter: 40 pixels per coarse column
      if (hx == 10'd799) begin
        x_sub <= 6'd0;
        x_lo  <= 4'd0;
      end else if (in_x) begin
        if (x_sub == 6'd39) begin
          x_sub <= 6'd0;
          x_lo  <= x_lo + 4'd1;
        end else begin
          x_sub <= x_sub + 6'd1;
        end
      end

      // 4. Vertical block counter: 40 lines per coarse row
      if (hx == 10'd799) begin
        if (vy == 10'd524) begin
          y_sub <= 6'd0;
          y_lo  <= 4'd0;
        end else if (vy < 10'd480) begin
          if (y_sub == 6'd39) begin
            y_sub <= 6'd0;
            y_lo  <= y_lo + 4'd1;
          end else begin
            y_sub <= y_sub + 6'd1;
          end
        end
      end

      // 5. Row prefetch during blanking, then swap the row buffer at the end
      // of the line so the next line starts with a valid registered row.
      if (hx == 10'd700) begin
        rom_y <= pref_row;
      end else if (hx == 10'd799) begin
        row_cur <= rom_data & w_mask;
      end

      // 6. Tear-free frame latch once per VGA frame during vertical blanking
      if ((vy == 10'd522) && (hx == 10'd0)) begin
        rom_kf <= cur_frame;
      end

      // 7. Registered VGA outputs
      px_out    <= vis_px;
      hsync_out <= hsync_in;
      vsync_out <= vsync_in;
    end
  end

  wire _unused = &{w_lo_m1, h_lo_m1, scale_m1, 1'b0};

endmodule

`default_nettype wire
