# How the picture-aware placer works

`job/sa.c` places the logic cells of a GF180MCU Tiny Tapeout 1x2 tile for each Bad Apple!! frame. All layouts share one circuit; only cell positions change so the silicon draws the picture while staying routable.

## 1. The problem, and why a normal placer is not enough

A chip is built from **logic cells** (gates and flip-flops) in horizontal **rows** of narrow slots called **sites**. This tile has 81 rows of 607 sites (49,167 total), each 0.56 um wide and 3.92 um high. Of 4,119 cells, 3,252 are movable, filling 30,675 sites; gaps later get **filler cells** (non-logic spacers). Wires called **nets** connect cell **pins**.

A normal placer only shortens nets so the **router** (which draws metal wires) can finish, spreading cells evenly. Here, white areas need logic cells and black areas should stay empty. Pushing cells out of black regions crowds wires until routing fails, so the placer balances wire length, picture, and congestion together.

## 2. Simulated annealing in plain words

**Simulated annealing** improves a layout one small move at a time. Each step proposes a move with cost change `d`:

- If `d <= 0` (better or equal), accept it.
- If `d > 0` (worse), accept with probability `exp(-d / T)`, where `T` is a temperature.

In code, it draws a uniform random `u` in `[0, 1)` and accepts when `d <= -T * ln(u)`. Occasional worse moves escape dead ends. `T` falls geometrically from `T0` to `T1`, then drops to `0` for the last 3% of moves (greedy polish).

Example: suppose `d = 4` (4 um of wire). At `T = 8`, `exp(-4 / 8) = 0.61` (61% kept). At `T = 0.5`, `exp(-4 / 0.5) = 0.0003` (0.03%), almost always rejected.

## 3. The cost: wire length, picture, and routability

Total cost sums three parts, all in micrometres of wire:

1. **Wire length**: **half-perimeter wire length (HPWL)** in um. For each net, take the smallest box around its pins; `width + height` approximates wire length.
2. **Picture**: each site has a blackness value from the frame mask. This term sums blackness over movable cell sites, times `lambda`.
3. **Routability price**: a congestion penalty against wire jams.

For routability, the tile splits into 8.4 um squares called **gcells** (42 x 39). Each net spreads horizontal wire `H` and vertical wire `V` across its box's gcells, and each movable cell adds its pin count to its centre gcell. Load is `L = H + 2V + 2 * pins`, averaged over a 3x3 neighbourhood. Predicted routing **violations** (wires that cannot fit) are:

```text
predicted violations = 7.255e-5 * max(0, L - 15)^3
```

This was fitted on violation maps from real detailed-routing runs. With `eta = -100`, one predicted violation costs 100 um of wire.

`lambda` trades picture against wire length: at `lambda = 12`, clearing one black site is worth up to 12 um of wire. Of 6,510 chips, 5,689 used `12`, 807 used `5`, and 14 used `2`.

## 4. The moves, and how the placement stays legal

A placement is **legal** when every cell sits on a row, aligned to sites, in bounds, with no overlaps. Because `job/sa.c` works directly on the site grid, accepted moves stay legal.

Each step picks a random movable cell and tries one move:

- **8% flip**: mirror horizontally in place, moving pins without changing sites.
- **17% sideways nudge**: shift up to 6 sites left or right in the same row.
- **35% jump near a connected pin**: pick a connected net and another pin on it, then aim nearby (within 15 sites, 3 rows).
- **40% random jump**: jump within a window that shrinks over the run. At the start it reaches about `range` rows up or down and `7 * range` sites left or right.

For both jumps, if the target midpoint holds a movable cell, it tries a **swap** 60% of the time (wider cells borrow adjacent free sites around narrower ones if available). Otherwise it **inserts** the cell, pushing neighbours left or right until gaps absorb them. Illegal moves (fixed cells, row edges, or too many neighbours) are rejected, and legality is re-checked at the end.

## 5. Why it is fast enough

Running 25 million moves in about 12 seconds on one core uses two shortcuts:

- **Affected nets only**: only nets attached to moved cells are recomputed (a stamp array prevents duplicates), and site blackness uses row prefix sums.
- **Price maps**: the 3x3 model's gradient becomes per-gcell prices, refreshed 300 times per run with damping (`0.15`). Wire prices sit in **integral images** (2D prefix sums), so the price over any net's box takes four lookups per direction.

`job/sa.c` writes its own `log` and `exp` without the maths library and builds with `-ffp-contract=off`, so x86 and ARM give identical placements.

## 6. Cold and warm starts

`job/run_frames.sh` uses two modes:

- **Cold**: from the taped-out placement, `T` 8 to 0.2, 25 million moves, jump range 24.
- **Warm**: from the previous frame's `.sites`, `T` 2 to 0.2, 12 million moves, jump range 6.

Adjacent frames are usually similar, so warm starts need half the moves and keep cells near their prior spots, making motion smooth between frames. The script tries `lambda 12` warm, then `12` cold, then `5` cold (fallback batches try `2` cold).

## 7. Measured results

Measured on frame 244 (about 38% black), one run each on one desktop CPU core (about 12 s cold, 6 s warm). On the GitHub runners used for the full run, placement took a median of 4 s per chip. "Logic sites on black" are cell sites weighted by blackness.

| run | wire length (um) | logic sites on black | predicted violations |
|---|---:|---:|---:|
| start (taped-out placement) | 197,837 | 10,640 | 2,265 |
| lambda 0 | 190,403 | 10,406 | 1,229 |
| lambda 5 | 192,417 | 8,507 | 1,270 |
| lambda 12 | 194,774 | 7,217 | 1,337 |
| lambda 20 | 199,358 | 6,210 | 1,459 |
| frame 245, warm from lambda 12 of 244 | 194,480 | 7,032 (7,215 before) | 1,348 |

Cold `lambda 12` accepted 1,721,708 of 25 million moves. Warm frame 245 accepted 592,989 of 12 million moves; 1,783 of 3,252 cells ended in a new place.

At `lambda = 0`, wire length and predicted violations drop below the start. Raising `lambda` clears black sites (10,406 to 6,210) while wire length and predicted congestion climb. `lambda = 12` clears nearly a third of black-area logic with wire length still under the start, and warm frame 245 adapts (7,215 to 7,032) in half the moves.

Predicted violations are only the model's early estimate for comparing placements, not the final result: every published chip was later routed to 0 violations.

## 8. Limits

- **No guaranteed optimum**: annealing is a heuristic, not an exact solver.
- **Model vs router**: the congestion curve is only a prediction; the router decides what passes, and failures fall back to cold starts or lower `lambda`.
- **Approximate picture**: logic fills 30,675 of 49,167 sites (62%). On mostly black frames, cells still must fit somewhere without breaking routing.

## 9. How to run it

Build:

```sh
gcc -O2 -ffp-contract=off -o sa job/sa.c -lm
```

Command line (`net.txt` and `black.f32` picture masks are prepared from the `farm-bundle` release):

```sh
./sa net.txt start.sites black.f32 out.sites lambda T0 T1 moves seed wH eta [dw capH capV capP range]
```

- `net.txt`: circuit file (cell widths, default sites, movable flags, net pins).
- `start.sites`: starting `x row flip` per cell, or `-` to use `net.txt`.
- `black.f32`: raw 81 x 607 float32 site-blackness grid.
- `out.sites`: output `x row flip` positions.
- `lambda`: picture weight per black site in um (`12`, `5`, or `2`).
- `T0`, `T1`: start and end temperatures (`8` to `0.2` cold; `2` to `0.2` warm).
- `moves`: moves in millions (`25` cold; `12` warm).
- `seed`: integer random seed (`1` cold; frame number warm).
- `wH`: horizontal wire weight (`1` normally).
- `eta`: routability weight (`-100` = 100 um per predicted violation; `0` off; `> 0` capacity mode).
- `dw`: optional displacement weight (default `0`; one argument, `displacement weight` in the usage comment).
- `capH`, `capV`, `capP`: optional gcell capacities (default `99`), used only when `eta > 0` (`capH` and `capV` together).
- `range`: optional initial jump range in rows (default `24` cold; `6` warm).
