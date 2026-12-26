<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This 1x2 Tiny Tapeout tile plays the full 219-second *Bad Apple!!* chiptune melody together with a synchronized silhouette video on a 640x480, 60 Hz VGA monitor. The video is a 10-second, 10 fps real-motion clip of the first chorus. Both are stored entirely in GF180 standard-cell logic, with no external memory.

- **One clock (25.175 MHz)**: A modulo-2098 counter makes a one-cycle 12 kHz clock enable (`25,175,000 / 2098 = 11,999.523 Hz`, -0.0040% error). There are no derived clocks.
- **Song engine (`player.v`, `song_rom.v`, `audio_synth.v`)**: Plays exactly the same 12 kHz bitstream as `shadow1229/tt03-bad-apple` (checked tick for tick against the original Verilog) from 153 phrase ids pointing at 22 phrases of up to 8 notes (215.9 s of music in a 219 s loop). It is a lean rewrite with 33 flip-flops instead of 175 and about 9,600 um2 of GF180 cells instead of 22,900 (see "Lean song engine" below). With `ui[2] = 0` (default), it drives the original TT03 1-bit square wave differentially on `uio[7]` and `uio[6]`. With `ui[2] = 1`, `audio_synth` replaces the square wave with a zero-DC 25% duty pulse wave at the same pitch. An exponential decay envelope shapes each note (max at note start, decaying ~23.4 times/s with a floor of 1 so it reaches 0 cleanly). The output goes through a 7-bit first-order sigma-delta DAC running at 25.175 MHz, centered at exact mid-rail (64/128) so that note attacks and rests produce no DC offset or thump.
- **Video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`)**:
  - Stores **100 window-consensus keyframes** at `16x12` coarse resolution, scaled 20x20 per half-coarse pixel to fill the 640x480 VGA frame. The committed ROM is in **clip mode**: real motion at **10 fps** for the first chorus, song time 56 s to 66 s (91.4% time-averaged pixel accuracy against the 80x60 source over that window). The clip loops for the whole song and is phase-locked to it: it starts at clip frame 40 after reset, so clip frame 0 lands exactly on 56 s, and from 56 s to 66 s picture and melody match the original video. Outside that window the same 10 s of motion keeps looping.
  - **Full-song mode** (the generator's default) spreads the keyframes over the whole 219.07 s instead and holds the last one; `--size 52` gives 106 keyframes (0.48 fps, one new picture every 2.1 s, 83.9% accuracy over the song), which also passes a local build (see "Generator knobs").
  - **Smooth edges (`ui[1] = 0`, default)**: reuses the two registered coarse row buffers (`row_cur`, `row_nb`) and symmetric up/down pixel-repeat counters (`x_sub`, `y_sub`) to evaluate a multiplier-free piecewise-linear signed distance along 45-degree corners, horizontal/vertical edges, and checkerboard junctions. The result is a 4-bit grey level (`0..12`). A 2x2 Bayer ordered dither with full frame-parity inversion (`t -> 3 - t` on alternate frames) quantizes this to 2-bit greyscale (`0..3`) on the Tiny VGA PMOD.
  - **Hard edges (`ui[1] = 1`)**: selects the original symmetric 4-neighbor Scale2x/EPX corner rounding in pure black and white (`32x24` effective blocks).
  - The keyframe counter advances only on the 12 kHz song enable (`1,200` ticks per keyframe in the committed clip ROM, `24,800` in the 106-keyframe full-song ROM), so audio and video stay locked for the full 219 s and pause and restart together; the song's loop pulse resets it to the generated start frame, so the clip stays in phase on every loop.
  - During vertical and horizontal blanking, `video_core` latches `video_rom` rows into two 16-bit row registers (`row_cur` and `row_nb`). The ROM logic then only has to settle within one 39.7 ns clock period, and pixels are drawn only from flip-flops.

## Pinout

| Pin | Direction | Function |
|---|---|---|
| `ui[0]` | Input | `pause` (1 freezes song and video together; VGA sync keeps running) |
| `ui[1]` | Input | `hard edges` (0 = smooth dithered edges, 1 = hard black/white Scale2x) |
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
4. The video and melody start together from `t = 0` and stay locked for the full 219 s; the 10 s chorus clip loops and matches the music from 56 s to 66 s (with a full-song ROM, the picture follows the whole song instead). Set `ui[0]` high at any time to pause both audio and video; the VGA monitor stays in sync. Set `ui[1]` high to switch between smooth dithered edges (0) and hard black/white Scale2x blocks (1). Toggle `ui[2]` at any time to switch audio modes. Pulse `rst_n` low to restart from the beginning.

## External hardware

- [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) on `uo[7:0]`
- [Tiny Tapeout Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) on `uio[7]` (or a piezo transducer across `uio[7]` and `uio[6]`)

## Generator knobs (`tools/gen_video_rom.py`)

`src/video_rom.v` and `tools/video_params.json` are generated from the 80x60 1-bit source frames by `tools/gen_video_rom.py`:

- `--clip-start <S> --clip-seconds <L> --fps <F>`: Clip mode. Stores `L * F` keyframes of real motion from song time `S` to `S + L` and loops them for the whole song, phase-locked so the clip lines up with the music at `S`. The committed ROM is `--clip-start 56 --clip-seconds 10 --fps 10` (100 keyframes, the first chorus).
- `--size <10..100>`: Full-song mode (no `--clip-seconds`): the percentage of the full 204-keyframe ROM to keep. `--size 52` (106 keyframes) passes a local build of this design: 0 routing/DRC/LVS/antenna errors, all 13 precheck checks, 56.4% Tiny Tapeout utilisation, 79.7% of the core in cells, +6.1 ns typical setup slack. To go back to it, run the generator with `--size 52` and no clip options.
- `--strategy <5|3b>`: Encoding strategy (`5` = half-res Boolean ROM + Scale2x, default; `3b` = polarity-aware 8-band contour with K=4 temporal interpolation).
- `--res <WxH>`: Effective resolution (`32x24` default, `40x30`, `48x36`, `64x48`).
- `--keyframes <N>` or `--fps <F>`: Override keyframe count directly.
- `--select <consensus|midpoint>`: Window majority-vote consensus (default) or midpoint snapshot per keyframe.

Clip sweep, all starting at 56 s and hardened locally with the Tiny Tapeout GF flow (LibreLane 3.0.14); area is Yosys GF180 synthesis area of the whole design, utilisation is the share of the core in cells after placement and repair:

| Clip | Keyframes | Synthesis area | Utilisation | Result |
|---|---|---|---|---|
| 15 s at 6 fps | 90 | 47,359 um2 | 71.2% | Fails: global routing 89.0% full; stopped at 3,414 violations after 4 passes |
| 15 s at 8 fps | 120 | 51,383 um2 | 78.7% | Fails: global routing 86.8% full; detailed routing stuck at 188 violations after 45 passes, stopped |
| 15 s at 10 fps | 150 | 53,576 um2 | 84.1% | Fails: global routing 94.1% full; stopped at 9,060 violations after 4 slow passes |
| 10 s at 15 fps | 150 | 55,238 um2 | 82.9% | Fails: detailed placement (DPL-0036) during clock-tree synthesis |
| **10 s at 10 fps** | **100** | **48,068 um2** | **73.7%** | **Passes**: global routing 68.7% full, 0 violations after 8 passes, precheck 13/13, 53.2% Tiny Tapeout utilisation |

15 s at 12 fps (180 keyframes, 56,943 um2) and 20 s clips (160 to 240 keyframes, 57,980 to 64,714 um2) were not built once the 15 s clips failed. The 15 s window looks like the problem rather than the frame rate: 6 fps has the fewest cells of all and still congests routing more than 8 fps, while the first 10 s at 10 fps routes easily. The 106-keyframe full-song ROM synthesises to 51,117 um2, about the same as the 15 s, 8 fps clip, yet routes far more easily (global routing 80.9% full, 0 violations after 17 passes), so for clips routing congestion, not cell area, is the limit.

Timing at 25.175 MHz (committed 10 s, 10 fps clip): +6.8 ns setup slack at the typical corner (25 C, 3.3 V) and no violations. The slow corner (125 C, 3.0 V) misses by 24.7 ns (29.7 ns with maximum wire RC). Every path that misses at the slow corner has several clocks to settle by construction. The video ROM address is registered at least 4 clocks before a row is latched, and the song state changes once every 2098 clocks (its long table paths are all gated by the 12 kHz enable). STA reports them anyway, because it runs without multicycle constraints. If CI placement or routing ever fails, step `--fps` down (10 s at 8 fps is 80 keyframes and 46,903 um2) or go back to the 106-keyframe full-song ROM.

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
- **Source frame data**: 80x60 1-bit Bad Apple frames from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player) (Apache-2.0); kept out of git (only the synthesized Boolean ROM is committed).
- **Prior art**: Inspired by [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple) (pure-gate Bad Apple video on Tiny Tapeout).
- **Audio synth inspiration**: 25% pulse, exponential envelope, and 1-bit sigma-delta DAC inspired by Andy Sloane's [tt08-nyan](https://github.com/a1k0n/tt08-nyan) ([Pure Silicon Demo Coding](https://www.a1k0n.net/2025/12/19/tiny-tapeout-demo.html)).
- **Original work**: *Bad Apple!!* shadow-art PV by Anira; song by Alstroemeria Records feat. nomico, arranged from the original composition by ZUN / Team Shanghai Alice.
