# How the picture-aware placer works

For each Bad Apple!! frame, `job/sa.c` decides where the logic cells go on a GF180MCU Tiny Tapeout 1x2 tile. The circuit is the same in every layout. The placer only moves its cells, so that the silicon draws the picture and the chip can still be routed.

## 1. The problem, and why a normal placer is not enough

A chip is built from **logic cells** (gates and flip-flops) that sit in horizontal **rows**. Each row is divided into narrow slots called **sites**. This tile has 81 rows of 607 sites, 49,167 in total, and each site is 0.56 um wide and 3.92 um high. The design has 4,119 cells. The placer can move 3,252 of them, and those fill 30,675 sites. The gaps are filled later with **filler cells**, which are spacers with no logic in them. The connections between cell **pins** are called **nets**.

A normal placer keeps the nets short and spreads the cells evenly, so that the **router**, the tool that draws the metal wires, can finish. This one also has to put logic in the white areas and keep it out of the black ones. If it pushes too many cells out of the black areas, the wires get so crowded that routing fails. It therefore has to weigh wire length, the picture and congestion against each other.

## 2. Simulated annealing in plain words

**Simulated annealing** improves a layout one small random move at a time. For each move it works out `d`, the change in cost:

- If `d <= 0`, the layout got better or stayed the same, so the move is kept.
- If `d > 0`, the layout got worse. The move is kept with probability `exp(-d / T)`, where `T` is called the temperature.

Keeping a bad move now and then lets the placer get out of dead ends. `T` falls geometrically from `T0` to `T1`, so bad moves become rarer as the run goes on. For the last 3% of moves `T` is `0`, and nothing that raises the cost is kept. In the code, the test is a uniform random `u` in `[0, 1)` and the condition `d <= -T * ln(u)`.

For example, take a move that adds 4 um of wire, so `d = 4`. At `T = 8` it is kept 61% of the time (`exp(-4 / 8) = 0.61`). At `T = 0.5` that drops to 0.03% (`exp(-4 / 0.5) = 0.0003`).

## 3. The cost: wire length, picture, and routability

The cost is the sum of three parts, all measured in micrometres of wire:

1. **Wire length**, estimated as **half-perimeter wire length (HPWL)**: draw the smallest box around a net's pins and add its width and height.
2. **Picture**: the frame mask gives every site a blackness value. The placer adds up the blackness of all sites covered by movable cells and multiplies the sum by `lambda`.
3. **Routability price**: a penalty for crowding the wires.

To estimate crowding, the placer divides the tile into 42 x 39 squares of 8.4 um, called **gcells**. Each net spreads its horizontal wire `H` and vertical wire `V` over the gcells in its box, and each movable cell adds its pin count to the gcell at its centre. The load of a gcell is `L = H + 2V + 2 * pins`, averaged over the 3x3 squares around it. The number of routing **violations** (wires that cannot fit) is then predicted as:

```text
predicted violations = 7.255e-5 * max(0, L - 15)^3
```

I fitted this curve to violation maps from real detailed-routing runs. With `eta = -100`, one predicted violation costs as much as 100 um of wire.

`lambda` sets how much wire the picture is worth. At `lambda = 12`, the placer will spend up to 12 um of extra wire to clear one black site. Of the 6,510 chips, 5,689 used `12`, 807 used `5`, and 14 used `2`.

## 4. The moves, and how the placement stays legal

A placement is **legal** when every cell sits on a row, lines up with the sites, stays inside the tile and overlaps nothing. `job/sa.c` works directly on the site grid, so every move it accepts leaves the placement legal.

Each step picks a random movable cell and tries one of these:

- **Flip** (8%): mirror the cell left to right. Its pins move, but it stays on the same sites.
- **Sideways nudge** (17%): move it up to 6 sites left or right in the same row.
- **Jump near a connected pin** (35%): pick another pin on one of the cell's nets and aim within 15 sites and 3 rows of it.
- **Random jump** (40%): jump somewhere inside a window that shrinks during the run. At the start the window reaches about `range` rows up or down and `7 * range` sites left or right.

If a jump lands on another movable cell, the placer tries to **swap** the two 60% of the time. A wider cell can take over free sites next to the narrower one if there are any. In all other cases it **inserts** the cell and pushes the neighbours left or right until the gaps absorb them. A move is rejected if it runs into a fixed cell or the end of the row, or if it would push too many neighbours. The whole placement is checked for legality again at the end.

## 5. Why it is fast enough

The placer gets through 25 million moves in about 12 seconds on one core because it takes two shortcuts:

- **It only recomputes what changed.** A move affects the nets on the moved cells and no others, and a stamp array stops any net from being counted twice. The blackness under a cell comes from prefix sums along the row.
- **It looks congestion up in price maps.** The gradient of the 3x3 model gives each gcell a price, refreshed 300 times per run with damping (`0.15`). The wire prices are stored as **integral images** (2D prefix sums), so pricing a net's whole box takes four lookups per direction.

`job/sa.c` has its own `log` and `exp` instead of using the maths library, and it is built with `-ffp-contract=off`. That makes x86 and ARM machines give identical placements.

## 6. Cold and warm starts

`job/run_frames.sh` starts the placer in one of two ways:

- A **cold** start begins from the taped-out placement and runs 25 million moves, with `T` going from 8 to 0.2 and a jump range of 24.
- A **warm** start begins from the previous frame's `.sites` and runs 12 million moves, with `T` going from 2 to 0.2 and a jump range of 6.

Neighbouring frames usually look alike, so a warm start needs only about half the moves. It also leaves most cells near where they were, which keeps the motion smooth. The script tries `lambda 12` warm first, then `12` cold, then `5` cold. The fallback batches also tried `2` cold.

## 7. Measured results

These are single runs on frame 244, which is about 38% black, using one desktop CPU core (about 12 s cold, 6 s warm). On the GitHub runners used for the full run, placement took a median of 4 s per chip. "Logic sites on black" counts cell sites weighted by blackness.

| run | wire length (um) | logic sites on black | predicted violations |
|---|---:|---:|---:|
| start (taped-out placement) | 197,837 | 10,640 | 2,265 |
| lambda 0 | 190,403 | 10,406 | 1,229 |
| lambda 5 | 192,417 | 8,507 | 1,270 |
| lambda 12 | 194,774 | 7,217 | 1,337 |
| lambda 20 | 199,358 | 6,210 | 1,459 |
| frame 245, warm from lambda 12 of 244 | 194,480 | 7,032 (7,215 before) | 1,348 |

The cold run at `lambda 12` accepted 1,721,708 of its 25 million moves. The warm run for frame 245 accepted 592,989 of 12 million, and 1,783 of the 3,252 cells ended up in a new place.

With no picture at all (`lambda = 0`), the placer beats the starting placement on both wire length and predicted violations. Raising `lambda` takes logic off the black sites, from 10,406 down to 6,210, but the wires get longer and the predicted congestion rises. At `lambda = 12`, nearly a third of the logic on black is gone and the wires are still shorter than at the start. The warm run then adapts to frame 245 (7,215 to 7,032) in half the moves.

The predicted violations are only useful for comparing placements. Every published chip was later routed to 0 violations.

## 8. Limits

- Annealing is a heuristic. It finds good placements, but nothing guarantees the best one.
- The congestion curve is a prediction, and the router has the final say. When a frame fails to route, the script falls back to a cold start or a lower `lambda`.
- The picture is approximate. Logic fills 30,675 of the 49,167 sites (62%), and on a mostly black frame those cells still have to fit somewhere without breaking the routing.

## 9. How to run it

Build:

```sh
gcc -O2 -ffp-contract=off -o sa job/sa.c -lm
```

Run (`net.txt` and the `black.f32` picture masks are prepared from the `farm-bundle` release):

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
