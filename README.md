# frame-farm

Batch place and route of the Bad Apple tile: one legal chip layout per video frame, same netlist as the taped-out design
on `main`. This branch has its own history and only holds what a runner needs to route one frame.

- `route/scratch.tcl`: OpenROAD route of one placement (`pos/`) from the post-CTS design `s3/k175_postcts.def`
- `pdk/`: the two GF180MCU standard cell LEF files the router reads (Apache 2.0, from the gf180mcu PDK)
- `.github/workflows/farm-pilot.yaml`: routes two known frames to compare speed and results
