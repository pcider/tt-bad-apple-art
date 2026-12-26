# Playing the chip in Verilator

This harness runs the whole design (`tt_um_pcider_bad_apple_vga`) cycle by cycle in [Verilator](https://www.veripool.org/verilator/), watches the output pins the way a monitor and a speaker would, and turns them into a video file with sound. It follows the approach Andy Sloane describes for his Tiny Tapeout demos ([Pure Silicon Demo Coding](https://www.a1k0n.net/2025/12/19/tiny-tapeout-demo.html)): compile the Verilog to C++ and render the simulated VGA and audio pins.

## Requirements

```sh
brew install verilator ffmpeg     # Verilator 5.x, ffmpeg with ffplay
```

The checks also need Python 3 (standard library only). The scripts expect both tools in `/opt/homebrew/bin`; edit `VERILATOR` in `build.sh` and `FFMPEG` in `run.sh` and `clip.sh` if yours live elsewhere.

## Quick start

From the repository root:

```sh
bash tools/sim_video/run.sh
```

This builds the simulator, plays the full 220 s (219 s of song plus 1 s), and writes to `.scratch/sim/` (git-ignored):

| File | What |
|---|---|
| `bad_apple_sim.mp4` | The whole run, 640x480 at 59.94 fps, with sound |
| `preview_10s.mp4` | 60 s to 70 s |
| `contact_sheet.png` | 24 evenly spaced frames |
| `bad_apple_audio.wav` | The audio pin, 48 kHz 16-bit mono |

It then checks three frames pixel for pixel against the Python reference of the active transform variant (`tools/gen_transform.py`), compares audio and video lengths, and runs a pause test. The full run is about 5.5 billion clock cycles and takes around 12 minutes on an Apple Silicon Mac (about 7.8 million cycles per second, a third of real time).

## A short clip

```sh
bash tools/sim_video/clip.sh 55 25 .scratch/transform
```

renders 55 s to 80 s (30 fps, with sound) to `.scratch/transform/bad_apple_<variant>_55s_25s.mp4` and checks three frames, each in the middle of a stored frame, pixel for pixel. The model always starts from reset, so it simulates the first 80 s (about 4 minutes).

## Running the simulator directly

After `build.sh` (which `run.sh` and `clip.sh` call), the binary is `.scratch/sim/build/sim_vga`:

```sh
.scratch/sim/build/sim_vga --seconds 10 \
  --video-cmd "ffmpeg -y -loglevel error -f rawvideo -pix_fmt rgb24 -s 640x480 -framerate 30 -i - -c:v libx264 -pix_fmt yuv420p out.mp4" \
  --frame-stride 2 --wav out.wav
```

| Option | Meaning |
|---|---|
| `--seconds S` | Simulated time from reset (default 220.07) |
| `--video-cmd "CMD"` | Shell command that receives raw `rgb24` 640x480 frames on stdin; leave it out for no video |
| `--frame-stride N` | Keep every Nth frame (2 gives 30 fps) |
| `--wav PATH` | Write the audio pin as a 48 kHz 16-bit WAV |
| `--dump-frame T:PATH` | Save the frame nearest time T (seconds) as raw `rgb24` (921,600 bytes); repeatable |
| `--pause-test START DUR RESUME` | Hold `ui[0]` (pause) high for DUR seconds at START and check that picture and sound freeze |
| `--ui-in N` | Drive `ui_in` with value `N` (`0`: default hard black/white; `2`: dithered grey; add `4` for enhanced audio) |
| `--quiet` | Less progress output |

To watch it live instead of writing a file, pipe into ffplay (it runs at about a third of real speed):

```sh
.scratch/sim/build/sim_vga --seconds 30 --frame-stride 2 \
  --video-cmd "ffplay -loglevel error -f rawvideo -pixel_format rgb24 -video_size 640x480 -framerate 30 -"
```

Sound is only written to the WAV, not played live.

## How it works

- **Inputs:** `ena = 1`, `ui_in = 0`, `uio_in = 0`, `rst_n` held low for a few cycles and then released, clock at 25.175 MHz.
- **Video:** like a monitor, it finds the frame from the HSYNC (`uo[7]`) and VSYNC (`uo[3]`) edges and samples the 2-bit colour pins (Tiny VGA PMOD order) on every visible pixel. It never looks inside the design, so it checks the real pin behaviour, timing included.
- **Audio:** it averages `uio_out[7] & uio_oe[7]` over each 48 kHz sample period (25,175,000 / 48,000 clocks), much as the audio PMOD's RC filter would, and also checks that `uio[6]` is always the inverse.
- **Speed:** Verilator runs with `--threads 1`, `-O3`, `-fno-case` and link-time optimisation. For this design, one thread was about 2.8 times faster than two.

## Changing the design

`build.sh` lists the top module and the Verilog sources explicitly. If you rename the top module or add source files, update the `--top-module` line and the file list (keep them in step with `info.yaml`). The video decoder assumes the Tiny VGA PMOD pinout and 640x480 at 60 Hz, so it also works for other Tiny Tapeout VGA projects that follow that standard.
