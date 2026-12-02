# 2026-12-02 — Valve Oil support, soft X/Y homing, re-home slip recovery

Released as `qidi-max4-v1.3.0`.

## Valve Oil support (changed files)

Valve Oil (formerly the TLTG macro pack) renamed most of its macros from
`OPTIMIZED_*` to `VO_*` in 26.11.22. It also installs its own Klipper
(`~/vo-klipper`), and falls back to QIDI's whenever its own can't start.

- **The chute macro is resolved before anything heats.** This affects
  `qidi_flow_ramp.py`, `qidi_pa_measure.py`, `qidi_flow_bed_search.py`,
  `qidi_pa_bed_measure.py` and `qidi_auto_cal_bed.py`. Each looks for the chute
  macro by role: `OPTIMIZED_MOVE_TO_TRASH`, then `VO_MOVE_TO_TRASH`. If neither
  exists, it refuses with "Nothing was heated". Valve Oil's Klipper silently
  accepts unknown commands, so without this check a renamed macro would have
  left the nozzle extruding wherever it stood.
- **`printer_setup.sh`** (shared by `install.sh` and the .exe) installs the
  modules into every Klipper tree present.
- **`install.sh`** retries the firmware restart once. Valve Oil's Klipper is
  slower to come up, and the first restart can fail with "Failed automated
  reset of MCU".

## Soft X/Y homing and re-home slip recovery (new: `qidi_home.py`)

This runs only on Valve Oil: it hooks nothing unless `_VO_PREP_XY_HOME` and
QIDI's closed-loop X/Y drivers are present.

- **Every `G28` X/Y.** After Valve Oil's find, each axis gets three taps at
  2 mm/s. Contact is sensed from the servo drivers' position error (0x39),
  because their stall signal is blind at low speed. Y is re-tapped after X.
  - One home repeats to 4-22 um, against ~150 um for Valve Oil's own homing.
  - It adds about 30-40 s per home.
- **`_VO_STEP_LOSS_RECOVER`** is replaced: retract, lift, re-home X/Y with the
  taps, chute, reheat, prime, wipe, return. Up to 3 recoveries per print.

Measurements and the reason for every choice are in `HOMING_DESIGN.md`. New
tests: `tests/test_home.py` and `tests/test_trash_macros.py`.

## Not in this release

`QIDI_ZOFFSET` (`qidi_zoffset.py`) is built but has never run hot, so it is
left out.
