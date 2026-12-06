<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This is a Verilog port of [shadow1229's TT03 Bad Apple player](https://github.com/shadow1229/tt03-bad-apple), which plays *Bad Apple!!* on a piezo speaker.

- The song is split into 153 phrases of at most eight repeated notes; ids below 16 are whole-note phrases (4th/8th notes), the rest are half-note phrases (8th/16th/triplet notes), with phrase 23 holding the triplets.
- A 5-bit phrase id selects a 32-bit packed array of eight 4-bit frequency ids, an 8-bit note-length array and a 3-bit note count (`phrase_db.v` / `phrase_db_2.v`).
- Each 4-bit frequency id indexes a small frequency table (`freq_db.v` / `freq_db_2.v`); `is_highkey` selects the transposed table late in the song.
- A 2-bit counter reads the phrase id, phrase data, note ids, then note frequency and length, driving a programmable divider that toggles the speaker.

The original design is Apache-2.0 licensed; see https://github.com/shadow1229/tt03-bad-apple for the sources and full description.

## How to test

Apply a 12 kHz clock to `clk` (the Tiny Tapeout demo board can generate it) and release `rst_n`. Connect a piezo speaker across `uo[0]` (speaker +) and `uo[1]` (speaker -); the design starts playing after the initial silent phrase. The outputs are complementary, so `uo[1]` is always the inverse of `uo[0]`.

## External hardware

Piezo speaker (or a small speaker with a series capacitor) connected across `uo[0]` and `uo[1]`.
