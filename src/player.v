/*
 * Copyright (c) 2023 shadow1229, 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Lean Bad Apple!! song player. Plays the same 12 kHz bitstream as
 * shadow1229/tt03-bad-apple (checked tick for tick by test/compare_tb.v)
 * with 33 flip-flops instead of 175:
 *   phrase_address : song position, same 8-bit phrase counter as TT03
 *   note_idx       : nibble of the phrase that is playing (7 down to last)
 *   cycle          : TT03 counter_cycle, free-running mod 4
 *   ticks          : TT03 ticks as an 11-bit LFSR stepped on cycle 3; all-ones
 *                    means TT03 ticks == 0 (the 4 silent ticks between notes)
 *   counter        : square-wave divider, as TT03
 *   speaker        : registered output, as TT03
 * Phrase, tone, divider and note length are looked up combinationally every
 * tick from src/song_rom.v (generated from the TT03 tables) instead of being
 * copied into registers.
 *
 * Outputs for audio_synth.v (no new state):
 *   note_start  : one-tick strobe (with ce) when a note or rest starts
 *   env_tick    : envelope decay strobe (~23.4 Hz, 2/3/5/10 ticks per note length)
 *   tone_count  : current square-wave divider count
 *   tone_period : divider of the sounding note (0 = rest or inter-note gap)
 */

`default_nettype none

module shadow1229_player (
    input  wire [7:0] io_in,
    input  wire       ce,
    output wire [7:0] io_out,
    output wire       song_wrap,
    output wire       note_start,
    output wire       env_tick,
    output wire [7:0] tone_count,
    output wire [7:0] tone_period
);

  wire clk   = io_in[0];
  wire reset = io_in[1];

  reg [7:0]  phrase_address;
  reg [2:0]  note_idx;
  reg [1:0]  cycle;
  reg [10:0] ticks;
  reg [7:0]  counter;
  reg        speaker;

  wire [4:0]  phrase_code;
  wire [6:0]  note;
  wire [7:0]  freq;
  wire [10:0] seed;

  wire is_highkey = (phrase_address >= 8'd129);
  wire last_note  = note[6];

  song_phrase_rom phrase_rom_i (
      .a(phrase_address),
      .d(phrase_code)
  );
  song_note_rom note_rom_i (
      .a({phrase_code, note_idx}),
      .d(note)
  );
  song_freq_rom freq_rom_i (
      .a({phrase_code[4], is_highkey, note[3:0]}),
      .d(freq)
  );
  song_len_rom len_rom_i (
      .a(note[5:4]),
      .d(seed)
  );

  wire gap         = (ticks == 11'h7ff);
  wire step        = ce && gap && (cycle == 2'd0);
  wire load        = gap && (cycle == 2'd3);
  wire next_phrase = step && last_note;

  assign io_out      = {6'b0, ~speaker, speaker};
  assign song_wrap   = next_phrase && (phrase_address == 8'd255);
  assign note_start  = ce && load;
  assign env_tick    = ce && (cycle == 2'd3) && ({ticks[8:7], ticks[4:0]} == 7'b11_10001);
  assign tone_count  = counter;
  assign tone_period = (gap && (cycle != 2'd0)) ? 8'd0 : freq;

  always @(posedge clk) begin
    if (reset) begin
      phrase_address <= 8'd0;
      note_idx       <= 3'd0;
      cycle          <= 2'd0;
      ticks          <= 11'h7ff;
      counter        <= 8'd0;
      speaker        <= 1'b0;
    end else begin
      // Counters take ce as their step so they need no separate enable
      phrase_address <= phrase_address + {7'd0, next_phrase};
      note_idx       <= next_phrase ? 3'd7 : (note_idx - {2'd0, step});
      cycle          <= cycle + {1'b0, ce};
      counter        <= (ce && (gap || (counter == 8'd0))) ? freq : (counter - {7'd0, ce});
      if (ce) begin
        if (cycle == 2'd3) begin
          ticks <= gap ? seed : {ticks[9:0], ticks[10] ^ ticks[8]};
        end
        speaker <= !gap && (counter != 8'd0) && (counter >= {1'b0, freq[7:1]});
      end
    end
  end

  wire _unused = &{io_in[7:2], 1'b0};

endmodule

`default_nettype wire
