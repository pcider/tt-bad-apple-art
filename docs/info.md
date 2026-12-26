<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This 1x2 Tiny Tapeout tile plays the full 219-second *Bad Apple!!* chiptune melody together with a synchronized silhouette video on a 640x480, 60 Hz VGA monitor. Both are stored entirely in GF180 standard-cell logic, with no external memory.

- **One clock (25.175 MHz)**: A modulo-2098 counter makes a one-cycle 12 kHz clock enable (`25,175,000 / 2098 = 11,999.523 Hz`, -0.0040% error). There are no derived clocks.
- **Song engine (`player.v`, `song_rom.v`, `audio_synth.v`)**: Plays exactly the same 12 kHz bitstream as `shadow1229/tt03-bad-apple` (checked tick for tick against the original Verilog) from 153 phrase ids pointing at 22 phrases of up to 8 notes (215.9 s of music in a 219 s loop). It is a lean rewrite with 33 flip-flops instead of 175 and about 9,600 um2 of GF180 cells instead of 22,900 (see "Lean song engine" below). With `ui[2] = 0` (default), it drives the original TT03 1-bit square wave differentially on `uio[7]` and `uio[6]`. With `ui[2] = 1`, `audio_synth` replaces the square wave with a zero-DC 25% duty pulse wave at the same pitch. An exponential decay envelope shapes each note (max at note start, decaying ~23.4 times/s with a floor of 1 so it reaches 0 cleanly). The output goes through a 7-bit first-order sigma-delta DAC running at 25.175 MHz, centered at exact mid-rail (64/128) so that note attacks and rests produce no DC offset or thump.
- **Video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`, `video_dur.v`)**, transform coded (after the transform study, `transform-study/REPORT.md`):
  - Stores **346 real frames, cut-timed**: instead of a new picture at a fixed rate, every frame starts on the song's 1/30 s grid (6,572 moments over 219.07 s) and stays up for a whole number of moments, from 1 moment (33 ms) in fast cuts to 229 moments (7.6 s) on still shots. `video_dur.v` holds each frame's duration minus one (8 bits, 346 entries).
  - Each frame is a whole-frame shift-add DCT with 6 horizontal x 4 vertical modes on a power-of-two basis (values in `-4, -2, -1, 0, 1, 2, 4`, so every product is a shift), with no temporal transform (T = 1). `video_rom.v` holds 346 x 24 = 8,304 coefficients as 3-bit sign-magnitude values; 84.5% are zero and only the 1,287 non-zero ones are listed, so the table synthesises as a sparse sum of products.
  - Races the beam with no frame buffer and no multipliers. In the horizontal blank before each row of 10x10-pixel cells (a 64x48 grid), one shared adder sums `c * psi_v(y) << s(u, v)` over the 4 vertical modes into six horizontal weights `R[0..5]` (24 clocks); during the line the same adder evaluates `sum_u R[u] * phi_u(x)` for the next cell, one mode per clock. The basis tables are folded at half width with a sign flip for odd modes.
  - **Grey (`ui[1] = 0`, default)**: the sum, clipped to a 0..12 ramp, is drawn with a 2x2 Bayer ordered dither inverted on alternate frames (`t -> 3 - t`) over the 4 grey levels of the Tiny VGA PMOD. **Hard (`ui[1] = 1`)**: the sum is thresholded at zero to pure black and white, which gives the crispest silhouettes.
  - **Timing**: the frame counter advances only on the 12 kHz song enable: a 400-tick moment counter steps through each frame's duration, so audio and video pause and restart together. The decoder latches the frame number once per VGA frame in vertical blank (line 522), so frames never tear, but a change reaches the screen 0.1 to 16.8 ms after it happens. Every frame change therefore fires early: the moment counter starts 352 song ticks (29.3 ms) ahead at reset and song wrap, and because a 400-tick moment is 0.016 ticks longer than 1/30 s, the lead shrinks to 247 ticks (20.6 ms) by the end of the song. Any starting lead from 286 to 416 ticks puts the scheduled frame on screen at all 6,572 moments (`python3 tools/gen_transform.py score --lead-sweep`); 352 is the centre of that window. An exact 399/400-tick moment counter (as in the sister design) is available in the generator (`exact_moments`) but costs about 2.4k um2 more.
  - `R` is 6 bits and the adder 8 bits, the narrowest widths that are exact for this ROM on every frame (`tools/gen_transform.py check T1`).
  - **Accuracy floor** (hard mode, `ui[1] = 1`, the mode the frames were chosen for): the picture on screen at every `t = k/30 s` of the whole-song chip simulation (Verilator, 640x480 area-scaled to 80x60, threshold 127) against the 80x60 source frame of that moment gives a mean of 87.25% pixel agreement, a 10th percentile of 80.15% and a worst moment of 77.08% (moment 1515, 50.5 s): no moment of the song falls below 75%. The chip simulation matches the reference model (`tools/gen_transform.py score`) moment for moment.

## Pinout

| Pin | Direction | Function |
|---|---|---|
| `ui[0]` | Input | `pause` (1 freezes song and video together; VGA sync keeps running) |
| `ui[1]` | Input | `hard black/white` (0 = dithered 4-level grey, 1 = hard black/white threshold) |
| `ui[2]` | Input | `audio mode` (0 = TT03 square wave, 1 = 25% pulse with per-note decay through a 25.175 MHz sigma-delta DAC) |
| `ui[7:3]` | Input | Unused |
| `uo[0]` | Output | Tiny VGA `R1` |
| `uo[1]` | Output | Tiny VGA `G1` |
| `uo[2]` | Output | Tiny VGA `B1` |
| `uo[3]` | Output | Tiny VGA `VSYNC` (active low) |
| `uo[4]` | Output | Tiny VGA `R0` |
| `uo[5]` | Output | Tiny VGA `G0` |
| `uo[6]` | Output | Tiny VGA `B0` |
| `uo[7]` | Output | Tiny VGA `HSYNC` (active low) |
| `uio[7]` | Output | 1-bit audio (`audio +`, TT Audio PMOD) |
| `uio[6]` | Output | Inverted 1-bit audio (`audio -`, differential piezo/speaker) |
| `uio[5:0]` | Input (Hi-Z) | Unused (`uio_oe = 8'b1100_0000`) |

The three MSB colour bits (`R1, G1, B1`) are driven identically, and so are the three LSB colour bits (`R0, G0, B0`). That gives 4-level greyscale with 2x2 frame-inverted Bayer dithering in smooth mode (`ui[1] = 0`) or pure black-and-white silhouettes in hard mode (`ui[1] = 1`).

## How to test

1. Plug a **Tiny VGA PMOD** into the `uo` output PMOD header and connect a 640x480 VGA monitor.
2. Plug a **TT Audio PMOD** into the `uio` bidirectional PMOD header (uses `uio[7]`), or connect a piezo speaker across `uio[7]` (`audio +`) and `uio[6]` (`audio -`).
3. Configure the Tiny Tapeout demo board RP2040 clock to **25.175 MHz** (`clock_hz: 25175000`), set `ui[0] = 0`, `ui[1] = 0`, and `ui[2] = 0` (TT03 square wave) or `ui[2] = 1` (enhanced 25% pulse + decay + sigma-delta DAC), and release `rst_n`.
4. The video and melody start together from `t = 0` and stay locked for the full 219 s. Set `ui[0]` high at any time to pause both audio and video; the VGA monitor stays in sync. Set `ui[1]` high to switch between dithered grey (0) and hard black and white (1). Toggle `ui[2]` at any time to switch audio modes. Pulse `rst_n` low to restart from the beginning.

## External hardware

- [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) on `uo[7:0]`
- [Tiny Tapeout Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) on `uio[7]` (or a piezo transducer across `uio[7]` and `uio[6]`)

## Transform generator (`tools/gen_transform.py`)

`src/video_core.v`, `src/video_rom.v` and, for the cut-timed variant, `src/video_dur.v` are generated by `tools/gen_transform.py` from the coefficient tables in `tools/transform/` (imported from the transform study, or for `T1` from the cut-timed design file with `import T1 --design <file>`). `python3 tools/gen_transform.py gen <variant>` selects a variant, `check <variant>` proves the decoder widths exact on every frame, `score` gives the exact hard-mode score of the schedule and of the picture on screen (latch-aware), and `bash test/run_video.sh` checks the RTL pixel for pixel against the stdlib port of the study's reference, including captures 5 song ticks either side of frame changes and around one-moment frames. Variants:

| Variant | Frames | Basis, modes, temporal | Synthesis area (whole chip) | Result |
|---|---|---|---|---|
| S2 | 512 (2.34 fps) | sa4, 6x5, 4-frame WHT | 60.5k um2 | Fails detailed placement (DPL-0036) |
| S6 | 384 (1.75 fps) | sa4, 6x5, 4-frame WHT | 58.0k um2 | Not built |
| L2b | 512 (2.34 fps) | pow2, 6x4, 4-frame WHT | 53.44k um2 | Default flow fails CTS placement; `more-l2b-safe` routes with all timing corners, a 4 ns transition limit, fanout 16, density 68%, no CTS NDR and delay cells excluded. |
| L2e (submission baseline) | 256 (1.17 fps) | pow2, 6x4, 2-frame WHT | 50.3k um2 | 0 routing/DRC/LVS/antenna errors, precheck 13/13, 55.0% Tiny Tapeout utilisation (69.3% of the core in cells), Metal3 68.3% at global routing |
| L2iopt (`r576-opt`, `r576-opt-pad`) | 576 (2.63 fps) | pow2, 6x4, 4-frame WHT | 56.1k um2 | `r576-opt` passes precheck 13/13 unpadded; `r576-opt-pad` adds cell padding (GPL 2, DPL 1) |
| T1 (active) | 346, cut-timed on 1/30 s moments | pow2, 6x4, no temporal transform | 60.2k um2 (video_dur 6.8k) | Not yet hardened |

`more-l2b-safe`: 69.36% Metal3 demand and zero global-route overflow, 60.02% Tiny Tapeout utilisation (69.35% of the core in standard cells). Route DRC, Magic DRC, LVS and antenna checks found zero errors; Tiny Tapeout precheck passed 13/13. At 25.175 MHz, extracted setup slack is +14.12 ns at nominal typical (25 C, 3.3 V), -10.89 ns at nominal slow (125 C, 3.0 V), and -13.57 ns at worst-RC slow. The build has 35 nominal typical slew violations, so it does not yet meet the zero-slew target. The L2e baseline had +12.18 ns typical and -17.30 ns worst-RC slow setup slack.

## Lean song engine

The TT03 player copied every table output into registers: the phrase id, the whole 32-bit phrase word, its lengths and note count, the frequency index and the divider. That is 101 flip-flops in the source and 175 after synthesis, because Yosys turns each table's address register into a wider register on its data.

The music depends only on the time since reset, so the rewrite keeps just the registers that count time and reads everything else from the tables on every tick:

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

Two testbenches check the rewrite. `test/compare_tb.v` runs the verbatim TT03 player next to the chip and compares the audio pin on every 12 kHz tick (300,000 ticks, plus 2,500 ticks with the real 2098 divider). `test/song_loop_tb.v` compares two whole song loops (9.5 million ticks, including the `song_wrap` pulse that restarts the video).

Some ideas did not pay off:

- Picking octaves by tapping divider bits (a1k0n's trick) is not bit-exact here. TT03's divider periods are `F + 1` ticks and half of its octave pairs differ by one tick. The duty cycle would change too.
- An LFSR for the 12 kHz divider or the square-wave divider saves nothing once the reload compare and the duty-cycle compare are counted.
- Sharing the 12 kHz divider with the VGA counters would make the tick jitter, since 2098 is not a multiple of 800.

For an add-on synth the player also exports `note_start` (one-tick strobe, with `ce`, when a note or rest starts) and `note_div` (the divider of the sounding note; period `note_div + 1` ticks, 0 = rest). The top level leaves both unconnected, so they cost nothing.

## Credits

- **Song player**: Adapted from [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple) (Apache-2.0).
- **Source frame data**: 80x60 1-bit Bad Apple frames from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player) (Apache-2.0); kept out of git (only the coefficient tables and generated ROM are committed).
- **Prior art**: Inspired by [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple) (pure-gate Bad Apple video on Tiny Tapeout).
- **Audio synth inspiration**: 25% pulse, exponential envelope, and 1-bit sigma-delta DAC inspired by Andy Sloane's [tt08-nyan](https://github.com/a1k0n/tt08-nyan) ([Pure Silicon Demo Coding](https://www.a1k0n.net/2025/12/19/tiny-tapeout-demo.html)).
- **Original work**: *Bad Apple!!* shadow-art PV by Anira; song by Alstroemeria Records feat. nomico, arranged from the original composition by ZUN / Team Shanghai Alice.
