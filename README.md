# yt-video: Bad Apple!! but every frame is a working chip

Batch place and route of the Bad Apple tile: one legal chip layout per video frame, same netlist as the taped-out design
on [`main`](https://github.com/pcider/tt-bad-apple-art) ([Tiny Tapeout GF26g](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/)). This branch has its own history and holds what a runner needs to route one frame, plus the video scripts.

**[METHODOLOGY.md](METHODOLOGY.md) explains the whole process, the checks and the known limits.**

- `route/scratch.tcl`: OpenROAD route of one placement (`pos/`) from the post-CTS design `s3/k175_postcts.def`
- `pdk/`: the two GF180MCU standard cell LEF files the router reads (Apache 2.0, from the gf180mcu PDK)
- `.github/workflows/farm-pilot.yaml`: routes two known frames to compare speed and results
- `job/run_frames.sh`: one range of frames inside the LibreLane image: picture placement, route, Metal4 picture,
  sign-off, renders. Its inputs (PDK subset, design, frame masks) are the `job_bundle.tar.zst` asset of the
  `farm-bundle` release, built by `job/build_bundle.sh`.
- `job/sa.c`: the picture-aware placer, explained in [PLACER.md](PLACER.md)
- `.github/workflows/farm-batch.yaml`: one batch of frame ranges per `farm/batch-NNN` branch; results go to the
  release of the same name. Runs only while the repository variable `FARM_ENABLED` is `true`.
- `video/`: scripts for the videos and the thumbnail
