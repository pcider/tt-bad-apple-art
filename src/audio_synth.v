/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Optional enhanced audio between the song player and the pins, inspired by
 * the synthesizer and sigma-delta DAC in a1k0n's TT08 Nyan Cat.
 *
 *   mode_in = 0: audio = the player's TT03 square wave, untouched.
 *   mode_in = 1: audio = a zero-DC 25% pulse wave at the same pitch with a
 *                per-note exponential decay, through a 7-bit first-order
 *                sigma-delta DAC at 25.175 MHz.
 *
 * Pulse: the player's tone divider counts tone_count down from tone_period
 * to 0, one step per song tick (period tone_period + 1 ticks), and speaker
 * is high for the first half of each period. The 25% pulse is speaker ANDed
 * with tone_count >= tone_period * 3/4 (tone_period/2 + tone_period/4): the
 * first quarter of the same divider period, so it rises on the exact same
 * ticks as the square wave (identical pitch and note onsets) and is low
 * wherever speaker is low (including rests and note boundaries).
 *
 * Envelope: vol = 42 at each note start, then vol -= (vol >> 3) | |vol on
 * every env_tick (23.44 Hz): an exponential decay (~-1.2 dB per tick, half
 * amplitude after about 0.22 s) with a floor of 1 so it reaches 0 cleanly
 * in 22 ticks (0.94 s).
 *
 * Zero-DC mix & DAC: amp = active ? vol[5:1] : 0 (range 0..21). To keep the
 * per-period average at exact mid-rail (64/128 = 0.5 VDD, 0 V differential)
 * across every envelope level and during rests, the 7-bit sample is:
 *   pulse = 1 (25% of period): 64 + 3*amp  (up to 127)
 *   pulse = 0 (75% of period): 64 - amp    (down to 43)
 *   rest / silent (amp = 0):   64          (12.59 MHz alternating idle)
 * Computed without a multiplier as {2'b01, ~amp} + (pulse ? {amp, 2'b00} : 0) + 1.
 * Since 0.25*(64 + 3a) + 0.75*(64 - a) = 64 for all a, note attacks and
 * envelope steps produce no DC shift or thump. A 7-bit first-order
 * sigma-delta accumulator at 25.175 MHz outputs the carry bit to sd_out.
 */

`default_nettype none

module audio_synth (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       mode_in,      // ui[2]: 0 = TT03 square, 1 = enhanced
    input  wire       speaker,      // player square wave (registered)
    input  wire [7:0] tone_count,   // player divider count
    input  wire [7:0] tone_period,  // player divider reload
    input  wire       note_start,   // a new note is loaded this tick
    input  wire       env_tick,     // envelope decay tick
    output wire       audio         // to uio[7] (uio[6] = ~audio)
);

  reg       mode;
  reg [5:0] vol;
  reg [6:0] acc;
  reg       sd_out;

  wire       active  = |tone_period[7:1];
  wire [7:0] quarter = {1'b0, tone_period[7:1]} + {2'b00, tone_period[7:2]};
  wire       pulse   = speaker && (tone_count >= quarter);
  wire [4:0] amp     = active ? vol[5:1] : 5'd0;
  wire [6:0] sample  = {2'b01, ~amp} + (pulse ? {amp, 2'b00} : 7'd0) + 7'd1;
  wire [5:0] vol_dec = {3'b000, vol[5:4], |vol};
  wire [7:0] acc_sum = {1'b0, acc} + {1'b0, sample};

  always @(posedge clk) begin
    if (!rst_n) begin
      mode   <= 1'b0;
      vol    <= 6'd0;
      acc    <= 7'd0;
      sd_out <= 1'b0;
    end else begin
      mode   <= mode_in;
      acc    <= acc_sum[6:0];
      sd_out <= acc_sum[7];
      if (note_start) begin
        vol <= 6'd42;
      end else if (env_tick) begin
        vol <= vol - vol_dec;
      end
    end
  end

  assign audio = mode ? sd_out : speaker;

  wire _unused = &{tone_period[0], 1'b0};

endmodule

`default_nettype wire
