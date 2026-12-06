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

## Art

On top of the song player logic, the macro `badapple_art` draws a grid of 160 evenly spaced frames from the *Bad Apple!!* shadow-art video on `Metal4` (GDS layer `46/0`, pixel pitch `0.56 um`, resolution `32x24` pixels per frame). `Metal5` (`81/0`) is reserved by Tiny Tapeout for the chip-level power grid and forbidden in `gf180mcuD` user projects, so the art uses `Metal4` with a `CLASS COVER` LEF macro obstructing only `Metal4` and vertical `Metal4` power stripes shifted to the left and right tile margins. Standard cells and `Metal1` through `Metal3` signal routing underneath remain unaffected.

### How to view

- Open the hardened tile GDS (or `macros/badapple_art.gds`) in KLayout or the Tiny Tapeout 3D GDS viewer and inspect layer `Metal4` (`46/0`).
- Frames are arranged in row-major order (frame 0 at top-left, 16 columns by 10 rows). Each `32x24` frame is bordered by a 1-pixel metal outline and separated from neighbors by a 1-pixel empty gutter, so you can crop frame by frame and play them back.
- To reconstruct the animation directly from the GDS locally, run `tools/play_gds.py`, which reads `macros/badapple_art.gds`, verifies a pixel-exact match against the source frames, and writes `tools/out/contact_sheet.png` and `tools/out/badapple_from_gds.gif`.

### Credits

- *Bad Apple!!* shadow-art PV by Anira.
- *Bad Apple!!* feat. nomico by Alstroemeria Records (original composition by ZUN / Team Shanghai Alice).
- The silicon art frames are a non-commercial fan-art homage and are not affiliated with or endorsed by the rights holders.
