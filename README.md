![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# Bad Apple!! song + video in gates

A chip that plays *Bad Apple!!* for 219 seconds: the melody on a speaker and the shadow-art video on a VGA monitor. Both are stored entirely in standard-cell logic, with no flash, RAM or external memory.

**Taped out on Tiny Tapeout GF26g: [see the chip](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/)**

| | |
|---|---|
| Shuttle | [TTGF26G](https://app.tinytapeout.com/shuttles/ttgf26g), GF180MCU, 1x2 tile, address 102 |
| Top module | `tt_um_pcider_bad_apple_vga` |
| Taped-out commit | [`b606191`](https://github.com/pcider/tt-bad-apple-art/tree/b606191f744506d3da9284b261a3e064667fc360) |
| Clock | 25.175 MHz |

- [Datasheet](docs/info.md): how it works, pinout and how to run it on the demo board
- [VGA Playground](https://vga-playground.com/?repo=https://github.com/pcider/tt-bad-apple-art): try it in the browser

## Bad Apple!! but every frame is a verified chip layout

[![Watch the video on YouTube](https://raw.githubusercontent.com/pcider/tt-bad-apple-art/yt-video/video/thumbnail/youtube-play.jpg)](https://www.youtube.com/watch?v=Clic4RbdkD4)

The [`yt-video`](https://github.com/pcider/tt-bad-apple-art/tree/yt-video) branch takes this circuit and gives every frame of the video its own chip layout: 6,510 of them, each placed, routed and checked so that its cells and wires draw the picture.

- [How it was made](https://github.com/pcider/tt-bad-apple-art/blob/yt-video/METHODOLOGY.md): process, checks and known limits
- [Releases](https://github.com/pcider/tt-bad-apple-art/releases): the layout and check results of every frame

## How it works

- **Song:** 153 phrase ids point at 22 short phrases, played as a 1-bit square wave on `uio[7]` (inverted on `uio[6]`). It is a smaller rewrite of shadow1229's TT03 player, with 33 flip-flops instead of 175, checked tick for tick against the original.
- **Video:** 175 keyframes, one every 1.25 seconds, stored as 16x12 pixels and smoothed to 32x24. They are drawn straight to 640x480 VGA at 60 Hz on `uo[7:0]`, with no frame buffer.
- **Sync:** song and video run from the same clock, so they cannot drift apart. `ui[0] = 1` pauses both, and a pulse on `rst_n` restarts them.

## How to test

On the demo board:

1. Plug a Tiny VGA PMOD into the output header, and a TT Audio PMOD (or a piezo across `uio[7]` and `uio[6]`) into the bidirectional header.
2. Select `tt_um_pcider_bad_apple_vga`, set the clock to 25.175 MHz, set `ui[0] = 0` and release `rst_n`.

In simulation, from the repository root:

```sh
make -C test              # VGA timing, audio and pause (needs cocotb)
make -C test song         # song player against the original TT03 player
make -C test video        # whole frames, checked pixel for pixel
make -C test audio        # melody against the TT03 recording
make -C test generated    # the ROM files match their generators
```

[test/README.md](test/README.md) explains each test and its expected output. All of them run in GitHub Actions on every push.

## Building it

- **ROMs:** `tools/gen_song_rom.py` writes `src/song_rom.v`. `tools/gen_video_rom.py --keyframes 175` writes `src/video_rom.v` from 80x60 1-bit frames, which are not included (`make -C test generated` downloads them).
- **Layout:** `gds/`, `lef/` and `gl/` hold the exact layout that was checked and submitted. The `gds` workflow packages those files without running the flow again.
- **Why 175 keyframes:** that is the most I could get to route in this tile. The default flow stopped at 131, and the settings in `src/config.json` got it to 175. The [datasheet](docs/info.md) has the details.

## Other versions

- **TTGF26F:** tag [`ttgf26f`](../../tree/ttgf26f) is an earlier submission (project 7467) with 131 keyframes and Bad Apple frames drawn in Metal4.
- **Experiments:** [EXPERIMENTS.md](EXPERIMENTS.md) lists the other designs, each on its own branch, and how their builds ended.

## Credits

The song player is a port of [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple), written by **shadow1229** for Tiny Tapeout TT03. The original design and its Verilog sources are licensed under the **Apache License 2.0**, and the ported sources in `src/` keep that licence. See [LICENSE](LICENSE).

The source frames come from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player). Prior art for video in gates: [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple).

*Bad Apple!!* is a song by ZUN (Team Shanghai Alice) from the Touhou Project, arranged by Alstroemeria Records (feat. nomico). The shadow-art video is by Anira. This project plays a simplified melody and low-resolution frames derived from these works. I do not claim them, and all rights remain with their owners.
