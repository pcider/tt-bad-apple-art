<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This 1x2 GF180 tile plays the *Bad Apple!!* melody and a synchronized black-and-white silhouette video on a 640x480, 60 Hz VGA monitor. Both are stored entirely in standard-cell logic, with no ROM macro, RAM or external memory.

- **One clock.** Everything runs from the 25.175 MHz VGA pixel clock, with no derived clocks. A modulo-2098 counter makes a one-cycle 12 kHz clock enable (25,175,000 / 2098 = 11,999.523 Hz, -0.0040%).
- **Song player** (`player.v`, `song_rom.v`). On each 12 kHz tick the player steps through 153 phrase ids that point at 22 phrases of up to 8 notes, and toggles a 1-bit square wave at the note's pitch. It is a lean rewrite of [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple) with 33 flip-flops instead of 175 (see "Lean song engine"). The output is the same bitstream, checked tick for tick against the original Verilog.
- **Keyframes in a Boolean ROM** (`video_rom.v`). The video is 175 keyframes, each 16x12 pixels at 1 bit per pixel, spaced evenly over the 219 s song (one new picture every 15,022 song ticks, 1.25 s). Each keyframe is the window consensus (per-pixel majority vote) of the source frames it stands for. The ROM is a `case` table on {keyframe, row} that synthesis turns into plain logic gates.
- **No interpolation.** Each keyframe is held until the next one. The only smoothing is spatial: a Scale2x/EPX pass (4-neighbour corner rounding) turns 16x12 into 32x24, and each of those pixels is drawn as a 20x20 block to fill 640x480.
- **Racing the beam** (`vga_sync.v`, `video_core.v`). There is no frame buffer. The keyframe index is latched once per VGA frame, in vertical blanking, so pictures change without tearing. During horizontal blanking the next coarse row is read from the ROM into two 16-bit row registers (`row_cur`, `row_nb`). The ROM logic therefore only has to settle between a registered address and a later latch, and Scale2x reads only flip-flops.
- **Lock and pause.** The keyframe counter advances only on the song's 12 kHz enable, so picture and music stay locked, and `ui[0]` pauses both by stopping that enable. VGA sync keeps running while paused.

All six colour outputs carry the same pixel bit, so the picture is pure black and white.

### After the song

The keyframe counter stops at the last keyframe, so the final picture stays on screen after 219 s. The player keeps running through silent phrases until its 8-bit phrase counter wraps, then the song and the video restart together. `test/song_loop_tb.v` reports the first wrap 4,743,368 song ticks (395.3 s) after reset and 4,764,264 ticks (397.0 s) per loop after that. The extra time is the silent phrase 0, which plays in full after a wrap but not after reset, so on repeat loops the melody starts about 1.7 s after the video. Pulse `rst_n` for a fully synchronized replay.

## Pinout

| Pin | Direction | Function |
|---|---|---|
| `ui[0]` | Input | `pause`: 1 freezes song and video together; VGA sync keeps running |
| `ui[7:1]` | Input | Unused |
| `uo[0]` | Output | Tiny VGA `R1` |
| `uo[1]` | Output | Tiny VGA `G1` |
| `uo[2]` | Output | Tiny VGA `B1` |
| `uo[3]` | Output | Tiny VGA `VSYNC` (active low) |
| `uo[4]` | Output | Tiny VGA `R0` |
| `uo[5]` | Output | Tiny VGA `G0` |
| `uo[6]` | Output | Tiny VGA `B0` |
| `uo[7]` | Output | Tiny VGA `HSYNC` (active low) |
| `uio[7]` | Output | `audio +`: 1-bit square wave (TT Audio PMOD input) |
| `uio[6]` | Output | `audio -`: inverted copy of `uio[7]`, for a piezo across both pins |
| `uio[5:0]` | Input | Unused (`uio_oe = 8'b1100_0000`) |

VGA timing is standard 640x480 at 60 Hz with a 25.175 MHz pixel clock: 800 clocks per line (640 active, 16 front porch, 96 sync, 48 back porch) and 525 lines per frame (480 active, 10 front porch, 2 sync, 33 back porch). Pixel and sync outputs are registered together, so they stay aligned.

The audio is an unfiltered 1-bit square wave. The TT Audio PMOD low-pass filters `uio[7]` with an RC filter; a piezo driven differentially across `uio[7]` and `uio[6]` needs no filter.

## How to test

### On the demo board

1. Plug a [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) into the output PMOD header (`uo`) and connect a VGA monitor.
2. Plug a [TT Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) into the bidirectional PMOD header (`uio`), or connect a piezo between `uio[7]` and `uio[6]`.
3. Select `tt_um_pcider_bad_apple_vga`, set the project clock to 25.175 MHz (`clock_hz` in `info.yaml`), drive `ui[0]` low and reset the project. With the MicroPython SDK:

   ```python
   tt.shuttle.tt_um_pcider_bad_apple_vga.enable()
   tt.clock_project_PWM(25_175_000)
   tt.ui_in.value = 0
   tt.reset_project(True)
   tt.reset_project(False)
   ```

   The same steps work from the Tiny Tapeout Commander app.

4. Picture and melody start together when reset is released. A new picture appears every 1.25 s, the melody lasts about 216 s and the video 219 s, after which the last picture holds (see "After the song").
5. Set `ui[0]` high to pause audio and video; the monitor stays in sync. Set it low to continue. Pulse `rst_n` low to start again from the beginning.

### In simulation

`make -C test` runs the cocotb tests (VGA timing, audio, pause). `make -C test video` checks whole frames pixel for pixel, `make -C test audio` checks the melody against the TT03 recording, and `make -C test song` compares the song player with the verbatim TT03 player. `test/README.md` in the repository lists every test and what to expect.

## External hardware

- [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) on `uo[7:0]`, and a VGA monitor
- [TT Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) on `uio[7]`, or a piezo across `uio[7]` and `uio[6]`

## Video ROM generator (`tools/gen_video_rom.py`)

`src/video_rom.v` and `tools/video_params.json` are generated from 80x60 1-bit source frames (not in the repository) by `tools/gen_video_rom.py`:

- `--keyframes <N>`: number of evenly spaced keyframes. The committed ROM uses `--keyframes 175` (87.1% time-averaged pixel accuracy over the whole video).
- `--size <10..100>`: alternative single knob, the percentage of the full 204-keyframe ROM to keep. The TTGF26F chip used `--size 64` (131 keyframes, 85.7% time-averaged accuracy).
- `--strategy <5|3b>`: encoding. `5` (default, used here) is the half-resolution Boolean ROM plus Scale2x; `3b` is a polarity-aware 8-band contour code with K=4 temporal interpolation.
- `--res <WxH>`: effective resolution (`32x24` default, `40x30`, `48x36`, `64x48`).
- `--fps <F>`: set the keyframe count from a frame rate instead.
- `--select <consensus|midpoint>`: per-keyframe window majority vote (default) or the midpoint frame.

## Build and timing

The layout is the local build `ls64p-k175-noguard`, made with the Tiny Tapeout GF flow (LibreLane 3.0.14). It has 0 routing DRC, Magic DRC, LVS and antenna errors and passes the Tiny Tapeout precheck 13/13. Cells fill 67.7% of the core, and Metal3 is at 93.8% in global routing.

Getting to 175 keyframes takes the build recipe in `src/config.json`: relaxed slew and fanout limits for the first design repair, no delay cells as buffers, no clock NDR, repair after global routing, and cell padding at 68% placement density. I also tried 185 keyframes, but that build stopped at global routing.

Timing at 25.175 MHz: +15.0 ns setup slack at the typical corner (25 C, 3.3 V) with no violations. The slow corner (125 C, 3.0 V) misses by 8.2 ns (10.9 ns with maximum wire RC). Every path that misses there has several clocks to settle by construction. The video ROM address is registered at least 4 clocks before a row is latched, and the song state changes once every 2098 clocks (its long table paths are all gated by the 12 kHz enable). STA reports these paths anyway, because it runs without multicycle constraints.

### Why the default flow stopped at 131 keyframes

I looked into this in a fanout experiment in December 2026. Above 131 keyframes, the resizer that runs after global placement is the first step to fail. Each ROM address flip-flop drives 60 to 115 minimum-size gates, and the shared decode terms that ABC builds drive 20 to 58. At the slow corner the resizer responds with 600 to 900 extra buffers and 500+ upsized gates, which takes 28k to 35k um2 in one step. Many of those gates are upsized only because their inputs still carry the 8 to 15 ns slews of those nets.

Size 64 (131 keyframes) passed with 0 routing, DRC, LVS and antenna errors and all 13 precheck checks (52.9% Tiny Tapeout utilisation, 78.1% of the core in cells). Sizes 68, 72, 80 and 100 failed detailed placement (DPL-0036) during design repair or clock-tree synthesis, on a few cells near the top edge where the pins pull the logic; with the original TT03 player, size 52 was the largest that passed.

Splitting the ROM into banks, each with its own copy of the address registers, does not help. ABC rebuilds the decode terms in every bank, so the high-fanout loads stay and the area grows (4 banks at 150 keyframes: +41 flip-flops, +4.3k um2, still 679 buffers and DPL-0036).

`SYNTH_STRATEGY "AREA 3"`, together with gating the ROM address with `vsync_in`, does get past placement (commit af18bc2; `rom_data` is never sampled during vertical sync). It needs only 108 to 142 repair buffers, and placement passes up to 220 keyframes with 82% of the core in cells. Routing fails instead. Metal3, the only horizontal routing layer, goes to 109% at 150 keyframes (3,455 global-routing overflows; 106% with 2 ROM banks, 128% with 4), against 83.7% for the 131-keyframe build. AREA 3 also maps the design to about 30% more cells (3,472 against 2,704 at 150 keyframes).

On this tile, more keyframes need fewer repair buffers rather than better buffering. The `src/config.json` recipe does that without changing the RTL.

## Lean song engine

The TT03 player copied every table output into registers: the phrase id, the whole 32-bit phrase word, its lengths and note count, the frequency index and the divider. That is 101 flip-flops in the source and 175 after synthesis, because Yosys turns each table's address register into a wider register on its data.

The music depends only on the time since reset, so the rewrite keeps just the registers that count time and reads everything else from the tables on every tick. It takes about 9,600 um2 of GF180 cells instead of 22,900, and the area saved goes to more keyframes.

| Register | Bits | Role |
|---|---|---|
| `phrase_address` | 8 | Song position (same phrase counter as TT03, wraps after 256 phrases) |
| `note_idx` | 3 | Nibble of the phrase that is playing; TT03's `counter_note` and `n_note` always moved together, so one counter plus a "last note" bit in the table replaces both |
| `cycle` | 2 | TT03 `counter_cycle`, free-running mod 4 (every note lasts a multiple of 4 ticks) |
| `ticks` | 11 | TT03 `ticks` as an 11-bit LFSR (one XOR instead of a 12-bit decrementer); all-ones stands for TT03 `ticks == 0`, and the four note lengths (326, 435, 652, 1304) are stored as LFSR seeds |
| `counter` | 8 | Square-wave divider, unchanged |
| `speaker` | 1 | Registered output, unchanged |

A few smaller changes save area too:

- The clock enable is folded into the counters (`x + ce`) instead of using an enable multiplexer per bit.
- The phrase-id table is written by song section: `a[7:4]` picks intro, verse or chorus, and `a[3:0]` the phrase inside it.
- A simulated-annealing search on GF180 synthesis area picked the phrase, tone and length codes in `song_rom.v`.

`src/song_rom.v` is generated by `tools/gen_song_rom.py` from the verbatim TT03 tables kept in `test/tt03_player_ref.v`, and the generator replays every note of the song through the new tables before writing them.

`make -C test song` checks the rewrite against the original. `test/compare_tb.v` runs the verbatim TT03 player next to the chip and compares the audio pin on every 12 kHz tick (300,000 ticks, plus 2,500 ticks with the real 2098 divider). `test/song_loop_tb.v` compares two whole song loops (9.5 million ticks, including the `song_wrap` pulse that restarts the video).

Some ideas did not pay off:

- Picking octaves by tapping divider bits (a1k0n's trick) is not bit-exact here. TT03's divider periods are `F + 1` ticks and half of its octave pairs differ by one tick. The duty cycle would change too.
- An LFSR for the 12 kHz divider or the square-wave divider saves nothing once the reload compare and the duty-cycle compare are counted.
- Sharing the 12 kHz divider with the VGA counters would make the tick jitter, since 2098 is not a multiple of 800.

For an add-on synth the player also exports `note_start` (one-tick strobe, with `ce`, when a note or rest starts) and `note_div` (the divider of the sounding note; period `note_div + 1` ticks, 0 = rest). The top level leaves both unconnected, so they cost nothing.

## Layout and submission

The project is submitted as a custom GDS. `gds/`, `lef/` and `gl/` hold the final GDS, LEF and powered netlist of the local build `ls64p-k175-noguard`, unchanged. `.github/workflows/gds.yaml` packages them with `tt-gds-action/custom_gds` instead of running place and route again. This revision has no Metal4 art, so the layout is exactly what the flow produced.

Before submission, this GDS passed the Tiny Tapeout precheck 13/13, including the full KLayout GF180 DRC. The flow's own checks on the same build found 0 routing DRC, Magic DRC, LVS and antenna errors.

The TTGF26F chip (Tiny Tapeout project 7467) is tag `ttgf26f`: 131 keyframes plus 575 small Bad Apple!! frames drawn in floating Metal4 after place and route, with an art viewer that reads them back out of the GDS.

## Credits

- **Original works**: *Bad Apple!!* is a song by ZUN (Team Shanghai Alice) from the Touhou Project, arranged by Alstroemeria Records (feat. nomico). The shadow-art video is by Anira. This project plays a simplified melody and low-resolution frames derived from these works. I do not claim them, and all rights remain with their owners.
- **Song player**: adapted from [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple) (Apache-2.0).
- **Source frames**: 80x60 1-bit frames from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player) (Apache-2.0). The frames are kept out of git; only the synthesized Boolean ROM is committed.
- **Prior art**: inspired by [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple) (Bad Apple video in pure gates on Tiny Tapeout).
