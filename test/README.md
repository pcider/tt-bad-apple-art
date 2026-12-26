# Tests

Every test runs from a clean checkout. Run the commands below from the repository root (`make -C test ...`), or `cd test` and use plain `make ...`. Each test prints a `PASS` or `FAIL` line and exits non-zero on failure. Their output is git-ignored and goes to `test/sim_build/`, `test/results.xml`, `test/tb.fst`, `test/out/`, `test/audio/out/` and `.scratch/`.

## Requirements

- [Icarus Verilog](https://steveicarus.github.io/iverilog/) (`iverilog` and `vvp`). CI uses the Ubuntu 24.04 package, and I run 13.0 locally.
- Python 3. Only the cocotb test needs packages: `pip install -r test/requirements.txt` (cocotb 2.1.0 and pytest; CI uses Python 3.11). The other tests only use the standard library.

## The tests

| Command | What it checks | Time |
|---|---|---|
| `make -C test` | cocotb (`test.py` on `tb.v`): 800x525 VGA timing, HSYNC and VSYNC pulse widths, colour pins all on or all off, `uio_oe = 0xC0`, `uio[6] = ~uio[7]`, the audio pin toggles, and `ui[0]` (pause) freezes the audio while the sync keeps running | 25 s |
| `make -C test song-compare` | `compare_tb.v`: the whole chip next to the verbatim TT03 player (`tt03_player_ref.v`), audio pin compared on every tick for 300,000 song ticks, then 2,500 ticks with the real 25.175 MHz / 2098 divider (11,999.523 Hz) | 45 s |
| `make -C test song-loop` | `song_loop_tb.v`: `src/player.v` next to TT03 for two whole song loops (9.5 million ticks), including the `song_wrap` pulse that restarts the video | 1 min |
| `make -C test video` | `run_video.sh`: `tb_video.v` captures five whole 640x480 frames from the `uo` pins (at 14, 29, 60, 121 and 218 s of song time) and `render_and_compare.py` checks them pixel for pixel against `tools/gen_video_rom.py`; PNGs go to `test/out/` | 40 s |
| `make -C test audio` | `audio/run.sh`: renders the whole song from the audio pin and matches its notes against the original TT03 recording ([audio/README.md](audio/README.md)) | 40 s |
| `make -C test generated` | `check_generated.sh`: `src/song_rom.v`, `src/video_rom.v` and `tools/video_params.json` come out of their generators byte for byte (downloads the 3.9 MB source frames once) | 10 s |

`make -C test song` runs both song testbenches. The times are for an Apple Silicon Mac. CI (`.github/workflows/test.yaml`) runs all of these on every push.

To get through the 219 s song quickly, the video and audio testbenches set `SONG_DIV_MAX` to 0 instead of 2097 (one song tick per clock), the first part of `compare_tb.v` sets it to 1, and `song_loop_tb.v` drives the player with `ce = 1`. The second part of `compare_tb.v` and the cocotb test run the design exactly as it is on the chip.

On `main` you should see these lines:

```text
COMPARE: fast_ticks=300000 mismatches=0 toggles=3844
COMPARE: real_ticks=2500 real_mismatches=0 div_period=2098 rate=11999.523Hz err=0.00397% diff_err=0
COMPARE: PASS
SONG_LOOP: ticks=9507633 wraps=2 first_wrap=4743368 loop=4764264 mismatches=0 wrap_errors=0
SONG_LOOP: PASS
VIDEO_COMPARE: frames=5 pixels=1536000 total_mismatches=0
VIDEO_COMPARE: PASS
NOTES: match_all=98.61% match_active=98.55% onsets=863/863 (100.00%)
AUDIO_TEST: PASS
GENERATED: PASS
```

## Gate-level simulation

The cocotb test also runs on the netlist of the submitted layout, `gl/tt_um_pcider_bad_apple_vga.v`, with the GF180 standard-cell models (1 to 2 minutes):

```sh
make -C test GATES=yes PDK_ROOT=/path/to/pdk   # the folder that contains gf180mcuD/
```

The layout was built with open_pdks `54435919abffb937387ec956209f9cf5fd2dfbee`. One way to get it is `ciel enable --pdk-family gf180mcu 54435919abffb937387ec956209f9cf5fd2dfbee`, which installs it under `~/.ciel`. A `test/gate_level_netlist.v` copied in by hand takes precedence over `gl/`. CI does not run this test, since the custom GDS flow has no gate-level job.

## Full-chip simulation

[tools/sim_video](../tools/sim_video/README.md) runs the whole design at the real 25.175 MHz clock in Verilator for the full song and writes a video file with sound (about 12 minutes). It is not part of CI.

## Waveforms

The cocotb test writes `test/tb.fst`:

```sh
gtkwave test/tb.fst
surfer test/tb.fst
```

For a VCD instead, change `tb.v` to `$dumpfile("tb.vcd");` and run `make -C test -B FST=`.
