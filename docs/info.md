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
- **Video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`)**, transform coded (after the transform study, `transform-study/REPORT.md`):
  - Stores **512 real frames** over the 219.07 s song (`2.34 fps`, a new picture every 0.43 s). Each frame is a whole-frame shift-add DCT with 6 horizontal x 5 vertical modes (integer `sa4` basis in `-4..4`, so x3 is the only extra adder), and every 4 consecutive frames are a 4-point Walsh-Hadamard transform of those coefficients. `video_rom.v` holds 128 groups x 4 x 30 = 15,360 coefficients as 3-bit sign-magnitude values; 87% are zero and only the 1,954 non-zero ones are listed, so the table synthesises as a sparse sum of products with low fanout.
  - Races the beam with no frame buffer and no multipliers. In the horizontal blank before each row of 10x10-pixel cells (a 64x48 grid), one shared adder sums `c * psi_v(y) * wht(t) << s(u, v)` over the 4 temporal and 5 vertical modes into six horizontal weights `R[0..5]` (120 clocks); during the line the same adder evaluates `sum_u R[u] * phi_u(x)` for the next cell, one mode per clock. The basis tables are folded at half width with a sign flip for odd modes.
  - **Grey (`ui[1] = 0`, default)**: the sum, clipped to a 0..12 ramp, is drawn with a 2x2 Bayer ordered dither inverted on alternate frames (`t -> 3 - t`) over the 4 grey levels of the Tiny VGA PMOD. **Hard (`ui[1] = 1`)**: the sum is thresholded at zero to pure black and white.
  - The frame counter advances only on the 12 kHz song enable (`5,134` ticks per frame) and the decoder latches the frame number in vertical blank, so frames never tear and audio and video pause and restart together.
  - `R` is 5 bits and the adder 8 bits, the narrowest widths that are exact for this ROM on every frame (`tools/gen_transform.py check`), against 8 and 11 bits in the study's RTL.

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

## Generator knobs (`tools/gen_video_rom.py`)

`src/video_rom.v` and `tools/video_params.json` are generated from the 80x60 1-bit source frames by `tools/gen_video_rom.py`:

- `--size <10..100>`: The percentage of the full 204-keyframe ROM to keep. The committed design uses `--size 64` (131 keyframes, 85.7% time-averaged accuracy), which fits because of the lean song engine. In local builds with the Tiny Tapeout GF flow (LibreLane 3.0.14), size 64 passes with 0 routing/DRC/LVS/antenna errors and all 13 precheck checks (52.9% Tiny Tapeout utilisation, 78.1% of the core in cells); sizes 68, 72, 80 and 100 fail detailed placement (DPL-0036) during design repair or clock-tree synthesis, on a few cells near the top edge where the pins pull the logic (size 80 also fails with the default 60% placement density). The resizer adds 600 to 900 buffers to the ROM's high-fanout nets, so post-repair area, not synthesis area, is the limit. With the original TT03 player, 52 was the largest size that passed.
- `--strategy <5|3b>`: Encoding strategy (`5` = half-res Boolean ROM + Scale2x, default; `3b` = polarity-aware 8-band contour with K=4 temporal interpolation).
- `--res <WxH>`: Effective resolution (`32x24` default, `40x30`, `48x36`, `64x48`).
- `--keyframes <N>` or `--fps <F>`: Override keyframe count directly.
- `--select <consensus|midpoint>`: Window majority-vote consensus (default) or midpoint snapshot per keyframe.

Timing at 25.175 MHz (size 64): +11.0 ns setup slack at the typical corner (25 C, 3.3 V) and no violations. The slow corner (125 C, 3.0 V) misses by 15.9 ns (19.3 ns with maximum wire RC). Every path that misses at the slow corner has several clocks to settle by construction. The video ROM address is registered at least 4 clocks before a row is latched, and the song state changes once every 2098 clocks (its long table paths are all gated by the 12 kHz enable). STA reports them anyway, because it runs without multicycle constraints. If CI placement or routing ever fails, step `--size` down (`52`, 106 keyframes, passed with the original, larger song engine).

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
