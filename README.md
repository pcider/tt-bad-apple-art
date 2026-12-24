![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# Bad Apple!! drawn in 6,510 chip layouts

This repository holds one small chip that plays *Bad Apple!!*, and a video in which **every frame is a different layout of that same chip**.

A chip layout is the drawing a factory works from: where each logic gate sits and how the wires join them. The same circuit can be laid out in countless ways. So for each frame of the video, the gates and wires were arranged to look like that frame, while still forming the complete circuit.

## What is new here

As far as I know, nobody had done these four things before:

1. **A video where every frame is its own chip layout.** The 6,572 frames use 6,510 different layouts, because identical frames share one. Each was placed, routed and checked separately.
2. **Pictures made from the working gates.** Chip art is usually extra metal added beside or on top of a circuit. Here the gates are the ink: they gather in the white areas and keep out of the black ones as far as they can.
3. **Real wires bent to follow the picture.** After a layout is finished, its top layer of signal wires (Metal4) is routed again to avoid black areas where it can. Every wire still joins the same pins. Leftover white space is filled with unconnected metal.
4. **A full-length song and video stored in logic gates.** The chip plays the melody and 175 small black-and-white pictures over all 219 seconds, with no memory chip, no RAM and no processor. The notes and pictures are built into the gates themselves.

The fourth is the chip that was **[taped out on Tiny Tapeout GF26g](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/)**, meaning it was sent to be manufactured. The first three are the video. Its layouts exist as files, not as manufactured chips.

**Were they really checked?** Every layout matches the circuit and has no errors in the main layout rule check (Magic DRC) or the antenna check. They are not ready to manufacture as they are: all of them miss timing in the slowest conditions (125 C, 3.0 V), and some metal density rules fail. They were also not simulated one by one.

More about the video, on the [`yt-video`](https://github.com/pcider/tt-bad-apple-art/tree/yt-video) branch:

- [How it was made](https://github.com/pcider/tt-bad-apple-art/blob/yt-video/METHODOLOGY.md): the process, checks and known limits
- [How the gates are placed](https://github.com/pcider/tt-bad-apple-art/blob/yt-video/PLACER.md): the program that balances picture against wiring
- [Releases](https://github.com/pcider/tt-bad-apple-art/releases): the layouts and check results

## The taped-out chip

It plays the melody on a speaker and the shadow-art video on a VGA monitor.

| | |
|---|---|
| Tiny Tapeout page | [Bad Apple!! song + video in gates](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/) |
| Shuttle | [TTGF26G](https://app.tinytapeout.com/shuttles/ttgf26g), GF180MCU, 1x2 tile, address 102 |
| Top module | `tt_um_pcider_bad_apple_vga` |
| Taped-out commit | [`b606191`](https://github.com/pcider/tt-bad-apple-art/tree/b606191f744506d3da9284b261a3e064667fc360) |
| Clock | 25.175 MHz |

- [Datasheet](docs/info.md): how it works, pinout and how to run it on the demo board
- [VGA Playground](https://vga-playground.com/?repo=https://github.com/pcider/tt-bad-apple-art): try it in the browser

## How it works

- **Song:** 153 phrase ids point at 22 short phrases, played as a 1-bit square wave on `uio[7]` (inverted on `uio[6]`). It is a smaller rewrite of shadow1229's TT03 player, with 33 flip-flops instead of 175, checked tick for tick against the original.
- **Video:** 175 keyframes, one every 1.25 seconds, stored as 16x12 pixels and smoothed to 32x24. They are drawn straight to 640x480 VGA at 60 Hz on `uo[7:0]`, with no frame buffer.
- **Sync:** song and video share one clock, so they stay locked. `ui[0] = 1` pauses both, and a pulse on `rst_n` restarts them.

## How to test

On the demo board:

1. Plug a Tiny VGA PMOD into the output header, and a TT Audio PMOD (or a piezo across `uio[7]` and `uio[6]`) into the bidirectional header.
2. Select `tt_um_pcider_bad_apple_vga`, set the clock to 25.175 MHz, set `ui[0] = 0` and release `rst_n`.

In simulation:

```sh
cd test
make                  # VGA timing, audio and pause
make audio            # melody against the TT03 recording
bash run_video.sh     # renders frames and checks them pixel for pixel
```

To compare the song with the original TT03 player, from the repository root:

```sh
iverilog -g2005 -o /tmp/cmp.vvp test/compare_tb.v $(grep -o '"[a-z_0-9]*\.v"' info.yaml | tr -d '"' | sed 's#^#src/#') && vvp /tmp/cmp.vvp | grep COMPARE
iverilog -g2005 -o /tmp/loop.vvp test/song_loop_tb.v src/player.v src/song_rom.v && vvp /tmp/loop.vvp   # two whole song loops
```

## Building it

- **ROMs:** `tools/gen_song_rom.py` writes `src/song_rom.v`. `tools/gen_video_rom.py --keyframes 175` writes `src/video_rom.v` from 80x60 1-bit frames, which are not included.
- **Layout:** `gds/`, `lef/` and `gl/` hold the exact layout that was checked and submitted. The `gds` workflow packages those files and does not run the flow again.
- **Why 175 keyframes:** it is the most that routed in this tile. The default flow stopped at 131, and the settings in `src/config.json` made the difference. The [datasheet](docs/info.md) has the details.

## Other versions

- **TTGF26F:** tag [`ttgf26f`](../../tree/ttgf26f) is an earlier submission (project 7467) with 131 keyframes and Bad Apple frames drawn in Metal4.
- **Experiments:** [EXPERIMENTS.md](EXPERIMENTS.md) lists the other designs, each on its own branch, and how their builds ended.

## Credits

The song player is a port of [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple), written by **shadow1229** for Tiny Tapeout TT03. The original design and its Verilog sources are licensed under the **Apache License 2.0**, and the ported sources in `src/` keep that licence. See [LICENSE](LICENSE).

The source frames come from [shadow1229/tt07-vga-player](https://github.com/shadow1229/tt07-vga-player). Prior art for video in gates: [spherule-dev/ttihp-bad-apple](https://github.com/spherule-dev/ttihp-bad-apple).

*Bad Apple!!* is a song by ZUN (Team Shanghai Alice) from the Touhou Project, arranged by Alstroemeria Records (feat. nomico). The shadow-art video is by Anira. This project plays a simplified melody and low-resolution frames derived from these works. It does not claim them, and all rights remain with their owners.
