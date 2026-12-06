<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This project plays the full 219-second *Bad Apple!!* chiptune melody alongside synchronized 640x480 @ 60 Hz VGA silhouette video, stored entirely in GF180 standard-cell logic gates on a 1x2 Tiny Tapeout tile with zero external memory.

- **Single-clock architecture (25.175 MHz)**: A modulo-2098 counter generates a single-cycle 12 kHz clock enable (`25,175,000 / 2098 = 11,999.523 Hz`, -0.0040% error) with no derived clocks.
- **Song engine (`player.v`, `phrase*_db.v`, `freq_db*.v`)**: A clock-enabled port of `shadow1229/tt03-bad-apple` that stores 153 repeated 8-note phrases and a frequency divider table in combinational ROMs, driving a 1-bit square wave differentially on `uio[7]` and `uio[6]`.
- **Synchronized video engine (`vga_sync.v`, `video_core.v`, `video_rom.v`)**:
  - Stores **106 window-consensus keyframes** at `16x12` coarse resolution spanning the full 219.07 s (`0.484 fps`), scaled 20x20 per half-coarse pixel to fill the entire 640x480 VGA frame cleanly.
  - **Smooth edges (`ui[1] = 0`, default)**: reuses the two registered coarse row buffers (`row_cur`, `row_nb`) and symmetric up/down pixel-repeat counters (`x_sub`, `y_sub`) to evaluate a multiplier-free piecewise-linear signed distance along 45-degree corners, horizontal/vertical edges, and checkerboard junctions, producing a 4-bit grey level (`0..12`). A 2x2 Bayer ordered dither with full frame-parity inversion (`t -> 3 - t` on alternate frames) quantizes this to 2-bit greyscale (`0..3`) on the Tiny VGA PMOD.
  - **Hard edges (`ui[1] = 1`)**: selects the original symmetric 4-neighbor Scale2x/EPX corner rounding in pure black and white (`32x24` effective blocks).
  - The keyframe counter advances strictly on the 12 kHz song enable (`24,800` ticks per keyframe), keeping audio and video locked across the full 219 s and pausing/restarting together.
  - During vertical and horizontal blanking, `video_core` latches `video_rom` rows into two 16-bit row registers (`row_cur` and `row_nb`) so ROM combinational depth only has to meet one 39.7 ns clock period and pixel rendering reads purely from flip-flops.

## Pinout

| Pin | Direction | Function |
|---|---|---|
| `ui[0]` | Input | `pause` (1 freezes song and video together; VGA sync keeps running) |
| `ui[1]` | Input | `hard edges` (0 = smooth dithered edges, 1 = hard black/white Scale2x) |
| `ui[7:2]` | Input | Unused |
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

The three MSB colour bits (`R1, G1, B1`) are driven identically and the three LSB colour bits (`R0, G0, B0`) are driven identically, producing 4-level greyscale with 2x2 frame-inverted Bayer dithering in smooth mode (`ui[1] = 0`) or pure black-and-white silhouettes in hard mode (`ui[1] = 1`).

## How to test

1. Plug a **Tiny VGA PMOD** into the `uo` output PMOD header and connect a 640x480 VGA monitor.
2. Plug a **TT Audio PMOD** into the `uio` bidirectional PMOD header (uses `uio[7]`), or connect a piezo speaker across `uio[7]` (`audio +`) and `uio[6]` (`audio -`).
3. Configure the Tiny Tapeout demo board RP2040 clock to **25.175 MHz** (`clock_hz: 25175000`), set `ui[0] = 0` and `ui[1] = 0`, and release `rst_n`.
4. The video and melody start together from `t = 0` and stay locked for the full 219 s. Flip `ui[0]` high at any time to pause both audio and video while keeping the VGA monitor synced; flip `ui[1]` high to switch between smooth dithered edges (0) and hard black/white Scale2x blocks (1); pulse `rst_n` low to restart from the beginning.

## External hardware

- [Tiny VGA PMOD](https://github.com/mole99/tiny-vga) on `uo[7:0]`
- [Tiny Tapeout Audio PMOD](https://github.com/MichaelBell/tt-audio-pmod) on `uio[7]` (or a piezo transducer across `uio[7]` and `uio[6]`)

## Generator knobs (`tools/gen_video_rom.py`)

`src/video_rom.v` and `tools/video_params.json` are generated from the 80x60 1-bit source frames by `tools/gen_video_rom.py`:

- `--size <10..100>`: Single scaling knob: the percentage of the full 204-keyframe ROM to keep. The committed design uses `--size 52` (106 keyframes, 83.9% time-averaged accuracy). Hardened locally with the Tiny Tapeout GF flow (LibreLane 3.0.14): sizes 80 to 100 fail detailed placement (the resizer adds 1,000+ buffers to the ROM's high-fanout nets), size 60 places but does not converge in detailed routing, sizes 45 and 52 pass with 0 routing/DRC/LVS/antenna errors (52: 66.7% of the 1x2 tile).
- `--strategy <5|3b>`: Encoding strategy (`5` = half-res Boolean ROM + Scale2x, default; `3b` = polarity-aware 8-band contour with K=4 temporal interpolation).
- `--res <WxH>`: Effective resolution (`32x24` default, `40x30`, `48x36`, `64x48`).
- `--keyframes <N>` or `--fps <F>`: Override keyframe count directly.
- `--select <consensus|midpoint>`: Window majority-vote consensus (default) or midpoint snapshot per keyframe.

Timing at 25.175 MHz: +13.6 ns setup slack at the typical corner (25 C, 3.3 V) and no violations; the slow corner (125 C, 3.0 V) misses by about 12 ns, so a hot chip would need a clock of about 19 MHz. If CI routing ever fails, step `--size` down to `45` (92 keyframes, also verified).

## Credits

- **Song player**: Adapted from [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple) (Apache-2.0).
- **Source frame data**: 80x60 1-bit Bad Apple frames from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player) (Apache-2.0); kept out of git (only the synthesized Boolean ROM is committed).
- **Prior art**: Inspired by [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple) (pure-gate Bad Apple video on Tiny Tapeout).
- **Original work**: *Bad Apple!!* shadow-art PV by Anira; song by Alstroemeria Records feat. nomico, arranged from the original composition by ZUN / Team Shanghai Alice.
