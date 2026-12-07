![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Bad Apple song player + silicon art (GF180 1x1)

A GF180 Tiny Tapeout `1x1` port of [shadow1229's TT03 Bad Apple player](https://github.com/shadow1229/tt03-bad-apple) with *Bad Apple!!* silicon art on `Metal4`. It plays *Bad Apple!!* on a piezo speaker connected across `uo[0]` and `uo[1]` from a 12 kHz clock.

- [Read the documentation for project](docs/info.md)
- [Read the art and GF180 constraint notes](docs/ART-NOTES.md)

## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip.

To learn more and get started, visit https://tinytapeout.com.

## How it works

- **Lean 33-FF song engine (`src/player.v`, `src/song_rom.v`)**: tick-for-tick identical to shadow1229's TT03 player (`test/compare_tb.v`: 3,000,000 ticks, 0 mismatches), storing the 153-phrase song in combinational ROMs instead of 175 flip-flops so the logic occupies ~20% of the `1x1` core.
- **Silicon art overlay (`macros/badapple_art.gds`)**: 207 `32x24` frames from *Bad Apple!!* arranged across nine 35mm cinema film strips with sprocket holes plus `BAD APPLE!!` / `MAX` banners on `Metal4` (`0.40 um` pixel pitch, 0 DRC violations from `tools/check_art_drc.py`). Alternate `0.56 um` film-strip (`macros/badapple_art_filmstrip.*`) and split `Metal3`+`Metal4` (`macros/badapple_art_m3m4_split.*`) macros are also included.

## How to test

Apply a 12 kHz clock to `clk` and release `rst_n`; connect a piezo speaker across `uo[0]` (speaker +) and `uo[1]` (speaker -). See [docs/info.md](docs/info.md) for details.

For RTL equivalence simulation against the TT03 reference player:

```sh
iverilog -g2012 -Wall -o compare_tb.vvp src/project.v src/player.v src/song_rom.v src/badapple_art.v test/tt03_player_ref.v test/compare_tb.v
vvp compare_tb.vvp
```

For cocotb tests:

```sh
cd test
make
```

To inspect the art macro without a layout viewer:

```sh
python3 tools/play_gds.py
```

## NOTICE

This project is a port of [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple), originally written by **shadow1229** for Tiny Tapeout TT03. The original design and its Verilog sources are licensed under the **Apache License 2.0**; the ported sources in `src/` retain that licence. See the repository's [LICENSE](LICENSE) file for the full Apache-2.0 text.
