# Automated Audio Verification

This suite verifies the melody produced by `tt_um_pcider_bad_apple_vga` (`uio_out[7]` / `uio_out[6]`) against the original TT03 Bad Apple!! reference recording (`tt03-bad-apple.wav`).

## Method (Following a1k0n)

This flow follows the hardware audio prototyping and verification workflow Andy Sloane (a1k0n) documented for his Tiny Tapeout 8 entries:

- [Pure Silicon Demo Coding: No CPU, No Memory, Just 4k Gates](https://www.a1k0n.net/2025/12/19/tiny-tapeout-demo.html) (Prototyping, Music, Synthesizer, Sigma-delta DAC, Retrospective)
- [TT08 Nyan Cat chip page](https://tinytapeout.com/chips/tt08/tt_um_a1k0n_nyancat) and [a1k0n/tt08-nyan](https://github.com/a1k0n/tt08-nyan) (`verilator/` simulation and `scripts/ripmusic.py`)

In that spirit, the test simulates the Verilog design cycle-by-cycle to stream the 1-bit audio pin into a 48 kHz WAV file, verifies the musical note sequence programmatically in Python, and optionally generates a side-by-side spectrogram and A/B stereo WAV for visual and listening checks.

## Reference Characterization

The reference is `generator/simulation.wav` from [shadow1229/tt03-bad-apple](https://github.com/shadow1229/tt03-bad-apple), a recording of the TT03 player's simulated output kept in that repository. It is 83 MB, so it is not in this repository; only the note list extracted from it is. To fetch it to the path the scripts expect:

```bash
mkdir -p .scratch/ref
curl -L -o .scratch/ref/tt03-bad-apple.wav https://raw.githubusercontent.com/shadow1229/tt03-bad-apple/eb6a8d3c619ff265d46cbb70338d93dfe17556b9/generator/simulation.wav
```

Inspecting it (48 kHz, mono, 64-bit IEEE float, 215.059 s, 10,322,839 samples) shows:

- Waveform: unfiltered 2-level digital square wave taking only `-0.75` and `+0.75`, after 56 leading `0.0` samples (1.17 ms), with no trailing silence.
- Apparent tick clock: `12,048.19 Hz` (`83 us` exact period, `3.984` samples per tick at 48 kHz; `1/12000 = 83.333 us` truncated to integer microseconds). Every one of its 81,731 transitions matches our RTL bitstream to within 0.50 samples (0.010 ms) at `3.984` samples/tick.
- Duration difference (215.06 s vs 219.07 s): the active melody (TT03 `phrase_id_db`, phrases 1..152) lasts `2,591,064` ticks = `215.931 s` at the chip rate (`25,175,000 / 2098 = 11,999.523 Hz`), followed by silent default phrases (phrases 153..255) until the phrase counter wraps at `4,743,368` ticks (395.3 s); the test captures the 219.07 s video window. Scaling `215.931 s` by the reference tick ratio (`12,048.19 / 11,999.52 = 1.004056`) gives `215.059 s`.

## How to Run

CI mode (requires only `iverilog` and Python 3 stdlib; uses the committed 14 KB `tt03_reference_notes.json`; CI runs it on every push):

```bash
make -C test audio
# or directly:
./test/audio/run.sh
```

Local full-WAV mode (compares directly against `.scratch/ref/tt03-bad-apple.wav`, cross-checks `.scratch/sim/bad_apple_audio.wav` if present, and writes `test/audio/out/spectrogram.png` and `test/audio/out/ab_compare.wav`):

```bash
./test/audio/run.sh --full
```

To regenerate `test/audio/tt03_reference_notes.json` from the local reference WAV:

```bash
python3 test/audio/extract_reference.py
```

## What It Checks

1. `tb_audio.v` simulates `tt_um_pcider_bad_apple_vga #(.SONG_DIV_MAX(12'd0))` for `2,628,840` ticks (`219.07 s`), asserting `uio_oe == 8'b1100_0000` and differential `uio_out[6] == ~uio_out[7]` on every tick and dumping `uio_out[7]` to `test/audio/out/ours_ticks.bin`.
2. `test_audio.py` renders `test/audio/out/ours.wav` at 48 kHz using the chip clock-enable rate (`25,175,000 / 2098 Hz`), tracks fundamental pitch (10 ms hop, 32 ms window), extracts note onsets, aligns ours to the reference by 2D cross-correlation over tempo ratio and offset, and enforces:
   - Frame MIDI match (all and active): `>= 98.0%`
   - Reference note onsets matched: `>= 98.0%`
   - Onset timing error: median `<= 5.0 ms`, 95th percentile `<= 15.0 ms`
   - Tempo ratio: within `[0.99, 1.01]`
   - Time offset: `|offset| <= 0.10 s`
   - Contiguous mismatched sections (`>= 100 ms`): `0`
   - Optional full-chip 25.175 MHz Verilator WAV cross-check (4 kHz 1-pole LPF, 8 windows): min Pearson `r >= 0.99`
