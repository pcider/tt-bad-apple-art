![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Bad Apple song player (GF180 port)

A GF180 Tiny Tapeout port of [shadow1229's TT03 Bad Apple player](https://github.com/shadow1229/tt03-bad-apple): it plays *Bad Apple!!* on a piezo speaker connected across `uo[0]` and `uo[1]`. The design runs from a 12 kHz clock.

- [Read the documentation for project](docs/info.md)

## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip.

To learn more and get started, visit https://tinytapeout.com.

## How it works

The song is stored as 153 phrase ids. Each phrase describes up to eight notes as packed 4-bit frequency ids plus per-note length bits, so the whole song fits in a small ROM instead of a note-by-note table. A small sequencer reads the phrase id, the phrase data and then each note's frequency and length, driving a programmable clock divider that toggles the speaker.

## How to test

Apply a 12 kHz clock to `clk` and release `rst_n`; connect a piezo speaker across `uo[0]` (speaker +) and `uo[1]` (speaker -). See [docs/info.md](docs/info.md) for details.

For RTL simulation, install the test requirements and run:

```sh
cd test
make
```

## NOTICE

This project is a port of [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple), originally written by **shadow1229** for Tiny Tapeout TT03. The original design and its Verilog sources are licensed under the **Apache License 2.0**; the ported sources in `src/` retain that licence. See the repository's [LICENSE](LICENSE) file for the full Apache-2.0 text.
