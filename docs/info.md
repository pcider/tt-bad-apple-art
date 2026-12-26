<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This 1x2 Tiny Tapeout tile plays the full 219-second *Bad Apple!!* chiptune melody together with a synchronized silhouette video on a 640x480, 60 Hz VGA monitor. Both are stored entirely in GF180 standard-cell logic, with no external memory.

- **One clock (25.175 MHz)**: A modulo-2098 counter makes a one-cycle 12 kHz clock enable (`25,175,000 / 2098 = 11,999.523 Hz`, -0.0040% error). There are no derived clocks.
- **Song engine (`player.v`, `song_rom.v`)**: Plays exactly the same 12 kHz bitstream as `shadow1229/tt03-bad-apple` (checked tick for tick against the original Verilog) from 153 phrase ids pointing at 22 phrases of up to 8 notes, and drives a 1-bit square wave differentially on `uio[7]` and `uio[6]`. It is a lean rewrite with 33 flip-flops instead of 175 and about 9,600 um2 of GF180 cells instead of 22,900 (see "Lean song engine" below).
- **Video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`, `schedule_rom.v`)**:
  - Stores **56 one-bit 16x12 frames** and reuses them over **237 timed display segments**. `schedule_rom.v` maps the segment index (0 to 236) to a 6-bit stored frame id and an 8-bit duration in 1/30 s moments (1 to 242 moments). The same frame can be shown any number of times, in any order.
  - Each stored frame is displayed as **plain 16x12 blocks of 40x40 VGA pixels**, with no Scale2x step, filling the whole 640x480 active area. The picture is a Boolean function of the frame id and row, synthesised straight into gates and read one row per scanline into a registered 16-bit row buffer.
  - The segment counter advances only on the 12 kHz song enable. A moment is 400 ticks on average, but the real enable is `25,175,000 / 2098 = 11,999.523 Hz`, so the start tick of moment k is exactly `int(k/30 * 25175000/2098) = floor(k * 1258750 / 3147)`. A 12-bit phase accumulator shortens one moment by one tick whenever `50/3147` wraps, which reproduces every boundary instead of falling one moment behind over 219 s. Pause freezes these counters and the song together.
  - `rom_kf` is latched once per VGA frame at `vy == 522`, and `video_rom` is read during horizontal blanking into `row_cur`, so a segment change never tears the visible frame and the ROM only has to meet one 39.7 ns clock period. The latch shows a change 0.1 to 16.8 ms after it happens, so every segment boundary fires 300 ticks (25.0 ms, `LEAD_TICKS` in `video_core.v`) before its moment boundary: the new picture reaches the screen 8.2 to 24.9 ms before the boundary moment, inside the moment before it. Without the lead the screen still shows the old segment at every one of the 236 boundary moments, and 101 of them fall below 75% (worst 14.38%).
  - **75% per-moment floor:** accuracy is measured over all 6,572 moments of the 219.07 s timeline. For moment k the picture is the VGA frame being scanned out at t = k/30 s, which shows the segment latched 3 lines before that frame began (with the 300-tick lead this is the segment scheduled for moment k, at every moment); the truth is source frame `min(6561, int(k/30 * 6562/219.07))` of the 80x60 source, and each shown 16x12 block is compared as a 5x5 source block over 4,800 pixels. The result is **mean 83.39%, 10th percentile 76.71%, worst 75.00%, zero moments below 75%**. The plain 400-tick approximation would show moment k-1 at that tick and drops 101 moments below 75% (worst 14.38%), which is why the phase accumulator is needed. `test/run_video.sh` checks the RTL pixel for pixel at 30 timestamps, including just after one-moment segments and at the end of the schedule. The whole-song Verilator run scored on the picture on screen at every moment gives the same numbers.
  - The two generated ROMs measure **11,777 um2** (video) and **9,024 um2** (schedule) on the GF180 library, 20,802 um2 total. The whole design measures **48,178 um2** with `.scratch/measure.sh`, against 48,398 um2 for the earlier 131-frame Scale2x design with the same flow (about 48.7k um2 in the build log), so the schedule table roughly offsets the smaller video ROM.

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

## Generator (`tools/gen_seg_rom.py`)

`tools/gen_seg_rom.py` reads `.scratch/ref/compress/best.npz` and writes `src/video_rom.v`, `src/schedule_rom.v` and `tools/video_params.json`. The JSON holds the 237-entry schedule, the 56 coarse frames, the VGA geometry, the 300-tick lead and a summary of the 75% measurement for the schedule (`accuracy`) and for the picture on screen with the lead and the vertical-blank latch (`accuracy_chip`); the generator refuses a schedule whose on-screen picture differs from it at any moment. The module also exposes `render_vga_frame_from_params` (one segment) and `render_vga_frame_at_tick` (one 12 kHz song tick), the Python reference renderers used by the tests. The generator uses only the standard library: it reads the small npz subset directly, so `python3 tools/gen_seg_rom.py` works without numpy. Widths follow the data: the frame id has clog2(frames) bits, the segment index clog2(segments) bits and the duration clog2(longest + 1) bits; the generator writes them into the ROM modules and into the generated `FRAME_BITS`, `SEG_BITS` and `DUR_BITS` localparams of `src/video_core.v` (6, 8 and 8 for this design). `--encoding hdelta` stores each frame as a 12-entry bank of horizontal deltas (`d[x] = row[x] ^ row[x-1]`) and rebuilds the row with a 15-XOR prefix chain inside `video_rom`; the ports and rows are unchanged.

The npz is the 75% floor solution from the compression study: 56 frames and 237 runs chosen by set cover, row snapping, pair merging and a frame-order search. It was verified independently against the raw 80x60 source (mean 83.3907, p10 76.7083, worst 75.0000, zero moments below 75). The previous 131-frame Scale2x design and its `tools/gen_video_rom.py` generator remain in git history for comparison.

The schedule table is 237 entries of `{frame_id[5:0], duration[7:0]}`. The direct 8-bit duration was the cheapest encoding in the study; 10-bit and 9-bit durations synthesise to the same area because the upper bits are constant, and 4-bit logarithmic codes roughly doubled the entry count and cost 1.9k to 2.7k um2 more. Durations longer than 255 moments would need a split run, but the longest here is 242.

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
