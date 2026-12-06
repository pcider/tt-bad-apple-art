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

On top of the song player logic, the macro `badapple_art` draws a grid of 160 evenly spaced frames from the *Bad Apple!!* shadow-art video on `Metal4` (GDS layer `46/0`, pixel pitch `0.56 um`, resolution `32x24` pixels per frame). `Metal5` (`81/0`) is reserved by Tiny Tapeout for the chip-level power grid and forbidden in `gf180mcuD` user projects, so the default commit-ready macro uses `Metal4` only with a `CLASS COVER` LEF macro obstructing only `Metal4` and vertical `Metal4` power stripes shifted to the left and right tile margins. Standard cells and `Metal1` through `Metal3` signal routing underneath remain unaffected.

An optional 2-layer variant (`macros/badapple_art_m3m4.gds` and `macros/badapple_art_m3m4.lef`) doubles capacity to 320 frames on a `1x1` tile by adding `Metal3` (`42/0`, same `0.28 um` width/space rules as `Metal4`). Frames are interleaved across layers in time order (`Metal4` holds even frames 0, 2, 4, ...; `Metal3` holds odd frames 1, 3, 5, ...) on the same `16x10` grid, so each layer alone is still a full-length flipbook at half rate. Note that obstructing both `Metal3` and `Metal4` above the logic leaves the router only `Metal1` and `Metal2` under the art area, which may not route cleanly; because of that routing risk, the default configuration stays on the `Metal4`-only macro.

To switch to the `Metal3`+`Metal4` variant in `src/config.json`, change `MACROS.badapple_art.gds` and `lef` to point at `dir::../macros/badapple_art_m3m4.gds` and `dir::../macros/badapple_art_m3m4.lef` (same cell name `badapple_art`, placement, and blackbox `src/badapple_art.v`). To regenerate it, run `python3 tools/gen_art.py --layers 46/0,42/0 --gds macros/badapple_art_m3m4.gds --lef macros/badapple_art_m3m4.lef --meta-prefix source_frames_m3m4`.

**Tested result (local Tiny Tapeout GF build, LibreLane 3.0.14):** the Metal4-only macro routes cleanly under the art (0 routing/DRC/LVS/antenna errors, all 13 precheck checks pass, no non-art Metal4 inside the art area). The `Metal3`+`Metal4` variant does not: with only `Metal1`/`Metal2` left under the art, detailed routing stalls (10,452 -> 8,260 -> 7,537 violations over the first three passes). Use the Metal4-only macro for submission.

### How to view

- Open the hardened tile GDS (or `macros/badapple_art.gds` / `macros/badapple_art_m3m4.gds`) in KLayout or the Tiny Tapeout 3D GDS viewer and inspect layer `Metal4` (`46/0`), plus `Metal3` (`42/0`) for the 2-layer variant.
- Frames are arranged in row-major order (frame 0 at top-left, 16 columns by 10 rows). Each `32x24` frame is bordered by a 1-pixel metal outline and separated from neighbors by a 1-pixel empty gutter, so you can crop frame by frame and play them back.
- To see the art without a layout viewer, run `python3 tools/play_gds.py` (no packages needed, ffmpeg for the GIF). It rebuilds every frame from `macros/badapple_art.gds` using the grid layout in `macros/badapple_art.json` and writes `tools/out/contact_sheet.png` (all frames in the tile grid) and `tools/out/badapple_from_gds.gif` (the flipbook, `--fps` to change speed). Add `--gds macros/badapple_art_m3m4.gds` for the 2-layer variant (also writes per-layer `contact_sheet_m4.png` and `contact_sheet_m3.png`). If `tools/gen_art.py` has been run, it also checks every pixel against the source frames.

### Credits

- *Bad Apple!!* shadow-art PV by Anira.
- *Bad Apple!!* feat. nomico by Alstroemeria Records (original composition by ZUN / Team Shanghai Alice).
- The silicon art frames are a non-commercial fan-art homage and are not affiliated with or endorsed by the rights holders.
