# yt-video: Bad Apple!! but every frame is a verified chip layout

[![Watch the video on YouTube](https://i.ytimg.com/vi/Clic4RbdkD4/maxresdefault.jpg)](https://www.youtube.com/watch?v=Clic4RbdkD4)

One chip layout per frame of the video: 6,510 layouts of the same circuit as the taped-out chip on [`main`](https://github.com/pcider/tt-bad-apple-art) ([Tiny Tapeout GF26g](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/)). This branch has its own history. It holds the scripts that made the layouts and the videos.

**Start here**

- [METHODOLOGY.md](METHODOLOGY.md): the whole process, the checks and the known limits
- [PLACER.md](PLACER.md): how the picture-aware placer works
- [Releases](https://github.com/pcider/tt-bad-apple-art/releases): the layout and check results of every frame

## Files

| path | what it is |
|---|---|
| `job/run_frames.sh` | makes a range of frames inside the LibreLane container: placement, routing, Metal4 picture, checks, renders |
| `job/sa.c` | the placer |
| `job/build_bundle.sh` | builds the input archive (PDK subset, design, frame masks) of the `farm-bundle` release |
| `job/` (the rest) | helpers used by the two scripts above, and a local test of the job |
| `route/` | OpenROAD routing scripts |
| `batches/` | which frames each batch made |
| `tools/` | plan batches, index the results, and find frames that still need a chip |
| `video/` | scripts for the videos and the thumbnail |
| `s3/`, `pos/`, `pdk/` | inputs of the pilot test: the design before routing, two placements, and two GF180MCU cell files (Apache 2.0) |

## Workflows

| workflow | what it does | how it starts |
|---|---|---|
| `farm-batch` | makes one batch and uploads the results to the release of the same name | a push to `farm/batch-NNN`, only while the repository variable `FARM_ENABLED` is `true` |
| `farm-index` | collects the check results from the releases | a push to `farm/index-NNN` |
| `farm-pilot` | routes two known frames to compare speed and results | by hand |

The run is finished and `FARM_ENABLED` is `false`. The old batch branches are gone, but the release tags `farm-batch-NNN` still point at the commits they ran from.
