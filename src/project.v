/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny Tapeout GF180 wrapper for shadow1229's TT03 Bad Apple player.
 * The original project is Apache-2.0 licensed:
 * https://github.com/shadow1229/tt03-bad-apple
 */

`default_nettype none

module tt_um_pcider_bad_apple (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock (12 kHz for this design)
    input  wire       rst_n     // reset_n - low to reset
);

  wire [7:0] speaker_out;
  wire       song_wrap;
  wire       note_start;
  wire [7:0] note_div;

  // The lean player takes {reset, clk} on io_in[1:0] and a 12 kHz tick enable.
  // Here clk is already 12 kHz, so ce is tied high.
  shadow1229_player player (
      .io_in     ({6'b0, ~rst_n, clk}),
      .ce        (1'b1),
      .io_out    (speaker_out),
      .song_wrap (song_wrap),
      .note_start(note_start),
      .note_div  (note_div)
  );

  // uo[0] = speaker +, uo[1] = speaker - (inverted speaker).
  assign uo_out  = {6'b0, ~speaker_out[0], speaker_out[0]};
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;

  // List all unused inputs and internal signals to prevent warnings
  wire _unused = &{ena, ui_in, uio_in, speaker_out[7:1], song_wrap, note_start, note_div, 1'b0};

  (* keep *) badapple_art u_art ();

endmodule
