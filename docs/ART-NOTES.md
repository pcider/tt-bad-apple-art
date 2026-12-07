# Bad Apple!! 1x1 Art Tile Notes (GF180 / TTGF26f)

## 1. Tiny Tapeout GF180 (gf180mcuD) Constraints

Sources checked locally and online:
- `~/tools/tt-harden/tt-support-tools/precheck/precheck.py` and `tech_data.py`
- `~/tools/tt-harden/tt-support-tools/project.py`, `project_info.py`, `librelane_utils.py`, `config_utils.py`, `tech.py`, `logo.py`
- `~/tools/tt-harden/builds/art-d24bb56/precheck_reports/results.md`, `src/user_config.json`, `src/config_merged.json`, `runs/wokwi/resolved.json`
- `~/tools/tt-harden/pdk-precheck/gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/{density.rb,mslot.rb,dummy_metal.rb,dummy_exclude.rb}`
- GF180MCU Design Manual sections 7.13 (`drm_07_14.html`) and 13.0-13.3 (`drm_13.html`, `drm_13_1.html`, `drm_13_3.html`)
- `TinyTapeout/ttgf-analog-template`, `TinyTapeout/tt-gds-action` (`action.yml`, `custom_gds/action.yml`, `precheck/action.yml`)
- `https://tinytapeout.com/guides/creating-silicon-art/`, `https://tinytapeout.com/specs/analog/`

### 1.1 Digital vs Custom GDS / Analog on GF180 (TTGF26f)
- GF180 shuttles support both standard LibreLane-hardened Verilog projects (`TinyTapeout/ttgf-verilog-template`, `tt-gds-action`) and custom GDS / analog / mixed-signal projects (`TinyTapeout/ttgf-analog-template`, `tt-gds-action/custom_gds` with `pdk: gf180mcuD`).
- Analog projects (those with `analog_pins > 0`) require at least a `1x2` tile (`tech/gf180mcuD/def/analog/` defines `1x2`, `2x2`, `3x2`, `4x2` only).
- A `1x1` slot (`346.64 x 160.72 um`, `tt_block_1x1_pgvdd.def`) is digital (`analog_pins: 0`). While `tt-gds-action/custom_gds` can package a hand-built or post-processed GDS/LEF for any `info.yaml` tile size if it passes all 13 precheck checks against `tt_block_1x1_pgvdd.def`, standard LibreLane hardening with a `CLASS COVER` art macro is directly supported, requires no manual pin/power wiring, and already passes 13/13 precheck checks (`art-d24bb56`).

### 1.2 The 13 GF180 Precheck Checks (`precheck.py`)
1. **Magic LEF read**: loads GF180 tech LEF + project LEF in Magic; rejects any LEF read errors or unknown layers.
2. **KLayout pin label overlapping drawing**: verifies every pin label overlaps its metal drawing shape.
3. **KLayout zero area**: rejects zero-area polygons.
4. **KLayout Checks**: verifies top cell name equals `top_module`, `PR_bndry` (`0/0`) exists, and no forbidden layers exist (`Metal5` `81/0`, `Metal5_Label` `81/10`).
5. **Pin check**: matches all digital IOs against `tt_block_1x1_pgvdd.def`, valid port layers (`Metal1_label`..`Metal4_label`), and power pins on `Metal4` (`>= 0.8 um` wide).
6. **Boundary check**: single top cell, no geometry outside the `346.64 x 160.72 um` tile boundary.
7. **Power pin check**: `VPWR` (`USE POWER`) and `VGND` (`USE GROUND`) exist in LEF and Verilog.
8. **Layer check**: all GDS layer/datatype and layer/texttype pairs must be in `valid_layers_gf180mcuD` (`tech_data.py`).
9. **Cell name check**: all cell names match `[A-Za-z0-9_$-]+`.
10. **KLayout GF180MCU DRC**: runs `gf180mcu.drc` (`variant=gf180mcuD`, `5LM`, `11K` top metal, `decks=all,-density,-antenna`). Enforces FEOL, BEOL, metal width/space/area, and `MSLOT` (max unslotted metal width `30 um`).
11. **Antenna check**: runs `gf180mcu.drc` with `decks=antenna`.
12. **Analog pin check**: checks `ua[0..5]` connectivity when `analog_pins > 0` (no-op for digital `1x1`).
13. **Verilog syntax check**: validates the submitted Verilog stub.

### 1.3 Layers, Metal Density, Fill, and Text/Logos
- **Allowed metal layers**: `Metal1` (`34/0`), `Metal2` (`36/0`), `Metal3` (`42/0`), `Metal4` (`46/0`). `Metal5` (`81/0`) and `Metal5_Label` (`81/10`) are forbidden and reserved for the chip-level power grid.
- **Metal density limits**: GF180 DRM 7.13 (`Mn.4`) and 13.3 specify a **minimum** metal density of `> 30%` (checked over `200 x 200 um` windows at `100 um` step; `density.rb` checks global die `< 30%` for M1..M5 and `< 14%` for Poly2). There is **no maximum metal density limit** in GF180 `density.rb` or DRM 7.13/13.3 (COMP+Dummy COMP has a `70%` max in `DCF.1d`, not metal). The binding upper bound on solid metal art is `MSLOTn.1`: maximum unslotted metal width is `30 um` in both X and Y simultaneously.
- **Does TT add fill, and does dense art break density?** Precheck explicitly excludes `density` (`all,-density,-antenna`) because Tiny Tapeout / wafer.space adds dummy metal fill at shuttle level after precheck. Dense art on `Metal4` (~40-65% local fill) does not break any max density rule, satisfies `> 30%` locally, and avoids `Metal4` dummy fill landing on the art (dummy metal has `DM.3 = 2.0 um` keepout from drawn metal). Note that shuttle-level `Metal5` power stripes and `Metal5` dummy fill sit above `Metal4` on the fabricated die (though `Metal4` remains clearly visible in 3D GDS viewers and partially visible through/around `Metal5` or after top-metal etch).
- **Text and logo layers**: GDS text/label layers (`Metal4_Label` `46/10`, `VTEXT` `63/63`) are non-physical annotations (stripped by `MAGIC_DEF_LABELS: 0` and not fabricated in metal). Tiny Tapeout's own chip logo (`logo.py`) renders text and graphics as physical `Metal4` (`46/0`) rectangles (`0.325 um` pixels). Any title, handle, or credit text meant to appear on silicon or in the 3D GDS viewer must be drawn as DRC-clean polygons on `Metal4` (or `Metal3`).

### 1.4 Config Survival (`src/config.json` -> `config_merged.json` -> `resolved.json`)
- `tt_tool.py --create-user-config` generates `src/user_config.json` (`librelane_utils.py`) and merges via `override_config(src/config.json, src/user_config.json)` (`project.py:489`, `config_utils.py:67`).
- **Overwritten by TT (`user_config.json`)**: `DESIGN_NAME`, `VERILOG_FILES`, `DIE_AREA`, `FP_DEF_TEMPLATE`, `VDD_PIN`, `GND_PIN`, `RT_MAX_LAYER`, `VDD_PIN_VOLTAGE`, `LIB_SYNTH`, `LIB_FASTEST`, `LIB_SLOWEST`, `DEFAULT_CORNER`, `STA_CORNERS`, `LIB` (plus `PDN_*` for micro tiles only).
- **Survives from `src/config.json`** (verified in `builds/art-d24bb56/runs/wokwi/resolved.json`):
  - `MACROS`, `IGNORE_DISCONNECTED_MODULES`, `ERROR_ON_DISCONNECTED_PINS`
  - `FP_PDN_VOFFSET` / `PDN_VOFFSET`, `FP_PDN_VPITCH` / `PDN_VPITCH`, `FP_PDN_MULTILAYER` / `PDN_MULTILAYER` (note: `FP_PDN_*` are deprecated aliases that still map to `PDN_*` in LibreLane 3.0.14)
  - Placement and routing controls: `FP_OBSTRUCTIONS`, `PL_SOFT_OBSTRUCTIONS`, `ROUTING_OBSTRUCTIONS`, `PDN_OBSTRUCTIONS`, `FP_MACRO_HORIZONTAL_HALO`, `FP_MACRO_VERTICAL_HALO`, `PL_TARGET_DENSITY_PCT`, `CLOCK_PERIOD`, `GRT_MACRO_EXTENSION`
  - Caution: LibreLane silently warns on unknown keys, and `FP_PDN_*` overrides `PDN_*` if both exist (`config_utils.py`).

## 2. Lean Song Engine Port

- Copied the 33-FF lean player (`src/player.v`, `src/song_rom.v`, `tools/gen_song_rom.py`, `test/tt03_player_ref.v`) from `~/repos/tt-bav-leansong` and removed the five old DB files (`freq_db*.v`, `phrase_db*.v`, `phrase_id_db.v`).
- In `src/project.v`, tied `.ce(1'b1)` because this tile's `clk` is already 12 kHz; kept differential speaker output on `uo[0]` (speaker +) and `uo[1]` (speaker -), with `uo[7:2]`, `uio_out`, and `uio_oe` driven to 0.
- Updated `info.yaml` (`source_files`) and `test/Makefile` (`PROJECT_SOURCES`).
- Verification:
  - `iverilog -g2012 -Wall` + `vvp` running `test/compare_tb.v` against `tt03_ref_player`: `COMPARE: ticks=3000000 mismatches=0 pin_errors=0 toggles=81732`, `COMPARE: PASS`.
  - `verilator --lint-only -Wall -Wno-DECLFILENAME`: 0 warnings, 0 errors.
- Area impact: reduces player logic from ~22.9k um2 (170 FFs, ~49.7% 1x1 utilisation in `art-d24bb56`) to ~9.6k um2 (33 FFs, ~21% of 1x1 core area), leaving ~79% of the tile logic-free.
