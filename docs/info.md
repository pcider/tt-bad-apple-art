<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This 1x2 Tiny Tapeout tile plays the full 219-second *Bad Apple!!* chiptune melody together with a synchronized silhouette video on a 640x480, 60 Hz VGA monitor. Both are stored entirely in GF180 standard-cell logic, with no external memory.

- **One clock (25.175 MHz)**: A modulo-2098 counter makes a one-cycle 12 kHz clock enable (`25,175,000 / 2098 = 11,999.523 Hz`, -0.0040% error). There are no derived clocks.
- **Song engine (`player.v`, `song_rom.v`)**: Plays exactly the same 12 kHz bitstream as `shadow1229/tt03-bad-apple` (checked tick for tick against the original Verilog) from 153 phrase ids pointing at 22 phrases of up to 8 notes, and drives a 1-bit square wave differentially on `uio[7]` and `uio[6]`. It is a lean rewrite with 33 flip-flops instead of 175 and about 9,600 um2 of GF180 cells instead of 22,900. The saved area pays for more video keyframes (see "Lean song engine" below).
- **Video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`)**:
  - Uses strategy 5 (half-resolution frames, registered row buffers and symmetric 4-neighbor Scale2x/EPX corner rounding) with **checkerboard interlace**.
  - Stores **262 half-frames** instead of 131 full frames, in the same ROM bits: half-frame `h` is the window-consensus `16x12` frame of window `h` of 262 evenly spaced windows over the 219.07 s, keeping only the pixels where `(x + y) % 2 == h % 2` (8 of the 16 pixels of each row). The picture at half-frame `h` takes those pixels from half-frame `h` and the others from half-frame `h - 1` (black for `h = 0`), so half the pixels change every 0.84 s: twice the update rate of the 131-keyframe design for the same 262 x 12 x 8 = 25,152 ROM bits. Scale2x then turns the merged `16x12` picture into **32x24 effective resolution**, scaled 20x20 to fill the 640x480 VGA frame.
  - The half-frame counter advances only on the 12 kHz song enable: half-frame `h` starts at song tick `floor(h * 20,067 / 2)` (even half-frames last 10,033 ticks, odd ones 10,034), so the 262 half-frames span the song exactly like the 131 frames did, and audio and video pause and restart together.
  - `video_core` latches the half-frame index once per VGA frame at `vy == 522`, which puts a change on screen 0.1 to 16.8 ms after it happens, so every switch fires 300 ticks (25 ms) early: the new picture reaches the screen 8.2 to 24.8 ms before its boundary tick (checked over all 261 switches at the real 2098 divider by `test/timing/run.sh`).
  - During vertical and horizontal blanking, `video_core` reads each needed coarse row twice, from half-frames `h` and `h - 1` (the registered ROM address steps down by one and back), and each read fills only the pixels of its own checkerboard parity in two 16-bit row registers (`row_cur` and `row_nb`). The ROM logic then only has to settle within one 39.7 ns clock period, and Scale2x reads only from flip-flops. The ROM is addressed by `{h, row}` and returns 8 bits; pixel `2k + ((h + row) & 1)` is bit `k`.

## Pinout

| Pin | Direction | Function |
|---|---|---|
| `ui[0]` | Input | `pause` (1 freezes song and video together; VGA sync keeps running) |
| `ui[7:1]` | Input | Unused |
| `uo[0]` | Output | Tiny VGA `R1` |
| `uo[1]` | Output | Tiny VGA `G1` |
| `uo[2]` | Output | Tiny VGA `B1` |
| `uo[3]` | Output | Tiny VGA `VSYNC` (active low) |
| `uo[4]` | Output | Tiny VGA `R0` |
| `uo[5]` | Output | Tiny VGA `G0` |
| `uo[6]` | Output | Tiny VGA `B0` |
| `uo[7]` | Output | Tiny VGA `HSYNC` (active low) |
| `uio[7]` | Output | 1-bit audio square wave (`audio +`, TT Audio PMOD) |
| `uio[6]` | Output | Inverted 1-bit audio (`audio -`, differential piezo/speaker) |
| `uio[5:0]` | Input (Hi-Z) | Unused (`uio_oe = 8'b1100_0000`) |

All six colour bits (`R1, G1, B1, R0, G0, B0`) carry the same value, so the picture is pure black and white.

## How to test

1. Plug a **Tiny VGA PMOD** into the `uo` output PMOD header and connect a 640x480 VGA monitor.
2. Plug a **TT Audio PMOD** into the `uio` bidirectional PMOD header (uses `uio[7]`), or connect a piezo speaker across `uio[7]` (`audio +`) and `uio[6]` (`audio -`).
3. Configure the Tiny Tapeout demo board RP2040 clock to **25.175 MHz** (`clock_hz: 25175000`), set `ui[0] = 0`, and release `rst_n`.
4. The video and melody start together from `t = 0` and stay locked for the full 219 s. Set `ui[0]` high at any time to pause both audio and video; the VGA monitor stays in sync. Pulse `rst_n` low to restart from the beginning.

## External hardware

- [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) on `uo[7:0]`
- [Tiny Tapeout Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) on `uio[7]` (or a piezo transducer across `uio[7]` and `uio[6]`)

## Generator knobs (`tools/gen_video_rom.py`)

`src/video_rom.v` and `tools/video_params.json` are generated from the 80x60 1-bit source frames by `tools/gen_video_rom.py`:

- `--size <10..100>`: The percentage of the full 204-keyframe ROM to keep. The committed design uses `--size 64 --checker` (262 half-frames in the bits of 131 keyframes, 83.4% time-averaged accuracy against 85.7% for 131 full keyframes, because half the pixels are always one half-frame old), which fits because of the lean song engine. The numbers below are for the 131-keyframe build. In local builds with the Tiny Tapeout GF flow (LibreLane 3.0.14), size 64 passes with 0 routing/DRC/LVS/antenna errors and all 13 precheck checks (52.9% Tiny Tapeout utilisation, 78.1% of the core in cells); sizes 68, 72, 80 and 100 fail detailed placement (DPL-0036) during design repair or clock-tree synthesis, on a few cells near the top edge where the pins pull the logic (size 80 also fails with the default 60% placement density). The resizer adds 600 to 900 buffers to the ROM's high-fanout nets, so post-repair area, not synthesis area, is the limit. With the original TT03 player, 52 was the largest size that passed.
- `--strategy <5|3b>`: Encoding strategy (`5` = half-res Boolean ROM + Scale2x, default; `3b` = polarity-aware 8-band contour with K=4 temporal interpolation).
- `--res <WxH>`: Effective resolution (`32x24` default, `40x30`, `48x36`, `64x48`).
- `--keyframes <N>` or `--fps <F>`: Override keyframe count directly.
- `--select <consensus|midpoint>`: Window majority-vote consensus (default) or midpoint snapshot per keyframe.
- `--checker`: Checkerboard interlace (the committed design: `--size 64 --checker`, 262 half-frames). Emits the half-frame ROM (address `{h, row}`, 8 bits) and `tools/video_params.json` with the half rows, the 300-tick lead and the time-averaged accuracy of the merged picture (83.4% against the source frames). `src/video_core.v` only plays checker ROMs. `--rom-layout pair` stores half-frames `2k` and `2k + 1` merged into 16-bit rows at `{k, row}` instead; it works with the same `video_core.v` but synthesises larger (see below).

Checkerboard interlace area (Yosys + ABC on the GF180 7-track library, whole design): 53,100 um2 against 47,560 um2 for the 131-keyframe design (+11.6%). The ROM has the same 25,152 bits but ABC compresses it less well (+17.6% on its own, 26,000 against 22,100 um2): neighbouring pixels now come from different time windows, so rows are less self-similar. Of the other layouts tried, merging half-frames `2k` and `2k + 1` into 16-bit rows (`--rom-layout pair`) gives a 29,900 um2 ROM and reordering the address bits 27,100 to 40,600 um2. `video_core` itself grows by 780 um2 with the same 94 flip-flops (the half-frame tick counter is 14 bits instead of 16): the second read per row needs a 9-bit step on the ROM address and a parity-masked load of `row_nb`. This build has not been hardened yet; with the ROM about as large as 154 full keyframes would be, placement and Metal3 routing are the risks.

Timing at 25.175 MHz (size 64): +11.0 ns setup slack at the typical corner (25 C, 3.3 V) and no violations. The slow corner (125 C, 3.0 V) misses by 15.9 ns (19.3 ns with maximum wire RC). Every path that misses at the slow corner has several clocks to settle by construction. The video ROM address is registered at least 4 clocks before a row is latched, and the song state changes once every 2098 clocks (its long table paths are all gated by the 12 kHz enable). STA reports them anyway, because it runs without multicycle constraints. If CI placement or routing ever fails, step `--size` down (`52`, 106 keyframes, passed with the original, larger song engine).

### Why 131 keyframes is the ceiling on a 1x2 GF tile

I looked into this in a fanout experiment in December 2026. Above 131 keyframes, the resizer that runs after global placement is the first step to fail. Each ROM address flip-flop drives 60 to 115 minimum-size gates and the shared decode terms that ABC builds drive 20 to 58. At the slow corner the resizer responds with 600 to 900 extra buffers and 500+ upsized gates, which takes 28k to 35k um2 in one step. Many of those gates are upsized only because their inputs still carry the 8 to 15 ns slews of those nets.

Splitting the ROM into banks, each with its own copy of the address registers, does not help. ABC rebuilds the decode terms in every bank, so the high-fanout loads stay and the area grows (4 banks at 150 keyframes: +41 flip-flops, +4.3k um2, still 679 buffers and DPL-0036).

Two changes together do get past placement: `SYNTH_STRATEGY "AREA 3"` (synthesis buffers internal nets to fanout 10) and gating the ROM address with `vsync_in` (commit af18bc2; `rom_data` is never sampled during vertical sync). The gating turns the address bits into internal nets, so synthesis buffers those as well. That leaves 108 to 142 repair buffers, and placement passes up to 220 keyframes (82% of the core in cells). Routing fails instead, because Metal3, the only horizontal routing layer, goes over capacity: 109% at 150 keyframes (3,455 global-routing overflows; 106% with the ROM split into 2 banks, 128% with 4), against 83.7% for the shipped AREA 0 build at 131. No local build above about 90% Metal3 has finished routing. AREA 3 maps the design to about 30% more cells (3,472 against 2,704 at 150 keyframes).

On this tile, more keyframes therefore need a smaller ROM rather than a better-buffered one. The gating plus AREA 3 is worth keeping for a larger tile, where placement rather than routing is the limit.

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
- **Original work**: *Bad Apple!!* shadow-art PV by Anira; song by Alstroemeria Records feat. nomico, arranged from the original composition by ZUN / Team Shanghai Alice.
