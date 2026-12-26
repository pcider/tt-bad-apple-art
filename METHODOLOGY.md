# Bad Apple!! but every frame is a verified chip layout: process and methodology

This is how 6,572 video frames became 6,510 separately placed, routed and checked chip layouts, and how the videos were
made from them. The numbers come from the result files of the run in December 2026.

## In short

- Every layout is the same circuit: `tt_um_pcider_bad_apple_vga`, a Tiny Tapeout GF180MCU 1x2 tile (346.64 x 325.36 um)
  that plays Bad Apple!! over VGA with sound, taped out on Tiny Tapeout GF26g. Only the physical layout changes.
- The picture appears twice in each layout: in **where the logic cells sit** (silicon) and in **the top wiring layer**
  (Metal4).
- Each layout is checked for design rules, a match with the netlist, connectivity, antenna errors and timing.
- The work ran on free GitHub Actions runners in about four days.

"Verified" here means that the layout matches the netlist of the taped-out design and passes the pass/fail checks in
section 6. It does not cover slow-corner timing or metal density, which are listed under known limits. The per-frame
layouts were not manufactured, and they were not simulated one by one.

## 1. Preparing the pictures

The source video has 6,572 frames at 30 fps. Each frame is scaled over the whole tile and turned into black and white
with hysteresis (a pixel turns white above 150 and stays white above 105), so edges do not flicker between frames.
Frames with the same picture as the one before share a chip.

## 2. Can a frame reuse the routing of the previous one?

I tested this first, because it would have saved most of the work. It does not help:

- OpenROAD's detailed router keeps existing wires only if nothing moved.
- After moving 94 cells and removing their 267 nets, the router started at 40,859 violations and aborted.

So every chip is routed from scratch. The **placement** can be reused, though. A frame can start from the cell positions
of the frame before it, which takes a few seconds and keeps the motion smooth.

## 3. Placing the cells (`job/sa.c`)

A normal placer only tries to keep wires short. This one is a simulated annealer on the real rows and sites, so its
result is always legal. It minimises three things together:

1. total wire length,
2. logic area on black parts of the picture, multiplied by a weight called lambda,
3. predicted routing violations.

Without the third term, placements that followed the picture could not be routed. I fitted the prediction to violation
maps from real routing runs: for each 8.4 um square, load = horizontal demand + 2 x vertical demand + 2 x pins, averaged
over 3x3 squares, and violations grow with the cube of the load above a limit.

I also tried greedy moves with a congestion budget, picture-shaped global placement, and shifting cells within rows.
Their pictures were weaker or could not be routed.

Lambda sets how strongly the picture pulls. 12 was the highest value that routed reliably in tests; at 20, one of three
test frames failed. Frames that did not route at 12 were tried again at 5, and the last 14 at 2.

| lambda | chips |
|---|---|
| 12 | 5,689 |
| 5 | 807 |
| 2 | 14 |

Placement took a median of 4 seconds per chip.

## 4. Routing (`route/scratch.tcl`, `job/watchlog.py`)

OpenROAD does global routing, then detailed routing. My scripts add three things around it:

- **Watchdog:** a run is stopped when its violations are far above a known good run, stop improving for 8 passes, or pass
  one hour. The next, easier setting is then tried.
- **Polish:** a second pass keeps all wires and works only around the remaining violations.
- **Repair rounds (ECO):** if a few violations are left, up to three small repair rounds follow.

| result | chips |
|---|---|
| clean without repair rounds | 5,408 |
| clean after 1 round | 941 |
| clean after 2 rounds | 130 |
| clean after 3 rounds | 31 |

Routing took a median of 12 minutes per chip including failed attempts, and up to 154 minutes.

## 5. Fill, finish and the Metal4 picture

1. **Fill cells** go into the gaps, chosen to support the picture: capacitor fill on white, plain fill on black.
2. **LibreLane** runs its finishing steps and writes the layout (GDS).
3. **Metal4 wires are routed again.** Lower layers and vias stay fixed. An A* router with negotiated congestion reconnects
   the Metal4 pieces, with black costing 7 times as much as white. A median of 2,736 pieces per chip were rerouted. A
   median of 287 could not be, and kept their original wire.
4. **Picture metal** fills the white areas that are still free, with spacing, width, area and slot rules respected. It is
   not connected to the circuit.

## 6. Checks on the final layout

| check | tool | result over 6,510 chips |
|---|---|---|
| Layout rules (DRC) | Magic | 0 errors on all |
| Layout matches netlist (LVS) | Magic + Netgen | match on all |
| Wiring still joins the same pins after the Metal4 changes | own extraction (KLayout) | pass on all |
| Antenna rules | KLayout, GF180MCU deck | 0 errors on all |
| Full rule deck | KLayout, GF180MCU deck | only metal density rules fail: 3 on 6,018 chips, 4 on 492 |
| Setup time, typical (25 C, 3.3 V) | OpenROAD | met on all, worst slack +1.15 ns |
| Setup time, slow (125 C, 3.0 V) | OpenROAD | **missed on all**, median -22.0 ns, worst -35.5 ns |
| Hold time, typical and slow | OpenROAD | met on all, worst slack +0.71 ns |

A frame counted as done only with Magic DRC 0, LVS match, connectivity pass and antenna 0.

## 7. Running it on GitHub Actions

One chip needs about 25 minutes of runner time, so I ran many machines at once.

- **Batches:** each batch of frame ranges had its own branch (`farm/batch-NNN`) and started the next one when it finished.
  The branches have since been removed. The release tags `farm-batch-NNN` keep the commits.
- **Runners:** free `ubuntu-24.04-arm` machines, up to 40 at once, with the LibreLane 3.0.14 container.
- **Same result everywhere:** the annealer avoids the system maths library, so x86 and ARM give identical placements.
- **Results outside git:** each range is uploaded as one archive to a release named after its batch.
- **Stopping and restarting:** ranges that are already uploaded are skipped, and a repository variable stops everything.

Batches 001 to 007 left frames unfinished: about 1,000 had not started when their job ran out of time, and 126 had
failed. Batches 008 and 009 retried them in ranges of at most 4 frames, and batch 010 finished the last 14, so every
frame has a passing chip. The main run went from 18 to 22 December 2026 and used about 2,770 hours of runner time on the
chips shown. Failed frames and lost jobs come on top of that.

## 8. Making the videos

- **Panels:** drawn from each chip's own GDS. The Metal4 panel uses a shading model of the metal and oxide layers, so it
  looks like a microscope photo, but it is a render.
- **4K video** (`video/dense4k/`): both panels plus per-chip statistics.
- **All-layers video** (`video/layers/`): 11 layers side by side, plus a stacked view, in 1080p or 4K.
- **Rendering:** in short segments whose frame counts are checked before they are joined.
- **Final checks:** 6,572 frames, full decode without errors, and source pictures compared with the original in every
  segment.
- **Sound:** the original song, or the chip's own audio output from simulation.

What the counters in the 4K video mean:

| counter | meaning | final value |
|---|---|---|
| chips built | different layouts shown so far | 6,510 |
| wires rerouted | Metal4 wire pieces routed again for the picture | 17,800,941 |
| routing errors cleared | violations after the first detailed routing pass, summed over chips; all ended at 0 | 28,088,519 |
| compute hours | routing, finishing, checking and rendering time of the chips shown | 2,770 |

The farm built 6,517 passing chips. Seven are not shown, because their frames reuse an identical earlier picture.

## Known limits

- **Slow-corner timing fails on every layout.** Cells were not resized after placement, and Metal4 detours add delay.
- **Metal density is too low** for some rules (M2.4, M5.4, MT.3 and sometimes M4.4).
- **The fast corner was not checked** in this run, so hold time there is unknown.
- **No per-layout simulation.** The case for correct function is that each layout matches the same netlist.
- **The picture is approximate.** Cells and wires can only move so far before the chip stops routing, so mostly black
  scenes and fine details are harder to read.

## Where to find things

| what | where |
|---|---|
| Taped-out design | branch [`main`](https://github.com/pcider/tt-bad-apple-art), and its [Tiny Tapeout GF26g page](https://tinytapeout.com/chips/ttgf26g/tt_um_pcider_bad_apple_vga/) |
| This flow | branch `yt-video` (this one) |
| Layouts and check results | releases `farm-batch-001` to `farm-batch-010` |
| Inputs for the runners | release `farm-bundle` |

Each range archive in a release has one folder per frame with `final.gds.gz` (the layout), `routed.odb.gz`,
`placement.pos`, `signoff.json` and `row.json` (results), the two panel images and the logs. `same_as.txt` marks a frame
that shares an earlier chip.

To rebuild frames, unpack the bundle and run this inside the LibreLane container:

```
job/run_frames.sh <first frame> <last frame> <bundle dir> <output dir>
```

The scripts in `video/` are the ones used for the videos. They expect this project's folder layout on the render
machine, so they need path changes to run elsewhere.

## Credits

Tools: OpenROAD, LibreLane, Magic, Netgen, KLayout, the GF180MCU open PDK and Tiny Tapeout.

Bad Apple!! original music by ZUN (Touhou Project). Arrangement by Alstroemeria Records feat. nomico. Shadow-art video
by Anira. All rights to the song and video remain with their owners.