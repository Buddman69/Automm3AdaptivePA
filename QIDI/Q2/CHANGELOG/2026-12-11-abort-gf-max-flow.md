# 2026-12-11 — abort_gf, max_flow, QMAX= and Stage 1's equilibrium limits

## Why

The strain gauge is part of the hotend, so swapping the hotend swaps the
load cell. A Phaetus Conch on a Q2 reads **85.6 counts/gf** (10 points, 65 to
1608 g against a scale, drift-corrected fit, R² 0.99996), against 178.76 for
the stock hotend measured the same way.

With `counts_per_gf` set right, the hardcoded 1650 gf force abort is the
problem. It was chosen for the stock cell's ~2000 gf rating. A Conch
needs far more force for the same flow: PETG at 250 °C read ~900 gf at
5 mm³/s, ~2,300 at 15, ~4,050 at 25 and ~4,570 at 26. So 1650 gf stops
Stage 1 near 11 mm³/s, below what that filament prints at every day, and
Stage 3 measures PA at fractions of that. Nothing in the .cfg could change it.

The same run raised two further needs:
- Stage 1's search went up to 60 mm³/s, past the hotend's rated flow
  (Phaetus gives 33 mm³/s for the Conch). There was no way to cap it.
- Stage 1's equilibrium tests (force sd over 35 gf, drift never under
  6 gf/s) were tuned on the stock cell. A cell that reads ~2× the force per
  mm³/s reads more noise and drift too. On the Conch, steps that had not
  slipped reached an sd of 36.6 gf (failing on "variance") and a drift of
  5.5 gf/s.

## What changed

All new options default to the old behaviour, so a .cfg that doesn't set
them runs exactly as before.

- `abort_gf` (default 1650) in `[qidi_flow_ramp]`, `[qidi_flow_bed_search]`,
  `[qidi_pa_measure]` and `[qidi_pa_bed_measure]`: the force abort, in the
  same gf the console prints. `ABORT_COUNTS=` still overrides it for one run.
- `max_flow` (default: the search's old 60 mm³/s ceiling) in
  `[qidi_flow_ramp]` and `[qidi_flow_bed_search]`: the search never commands
  more, a larger `MAXQ=` is refused, and if nothing fails below it, it is
  taken as the limit (said so in the console).
- `max_flow` (default unset) in `[qidi_pa_envelope]`: a `QMAX` above it is
  refused.
- `QMAX=` on `QIDI_AUTO_CALIBRATE` and `QIDI_AUTO_CALIBRATE_BED`: uses a
  given max flow (e.g. from a slicer flow test) and skips Stage 1. Checked
  against `[qidi_pa_envelope]`'s `max_flow` before anything heats or moves.
  `DRY=1` now leaves out Stage 1 with `QMAX=` or `SKIP_FLOW=1`, where it used
  to list it regardless, and numbers the plan's steps without gaps. The
  opening line says "flow search, then PA" only when Stage 1 will run.
- `variance_gf` (default 35) and `settled_slope_gf_s` (default 6) in
  `[qidi_flow_ramp]` and `[qidi_flow_bed_search]`: Stage 1's "variance" and
  "no equilibrium" limits. `VARIANCE_ABORT=` still overrides the first for
  one run.
- Each Stage 1 step in `flow_ramp.json` records `t0`, its start on Klipper's
  reactor clock, so a step can be lined up with other logs from the same
  Klipper. The reports also record `counts_per_gf`, `variance_gf` and
  `settled_slope_gf_s`.
- `qidi_calibration_q2.cfg` documents all of them, commented out at their
  defaults.

`tests/test_abort_gf_max_flow.py` (new, 59 checks):
- the defaults are unchanged;
- each abort follows `abort_gf`;
- the search stops at `max_flow` and takes it as the limit;
- `QMAX` above `max_flow` is refused by the envelope and both orchestrators,
  before anything runs;
- `DRY=1` shows the plan that will really run, numbered without gaps, and
  the opening line mentions the flow search only when it runs;
- noise and drift that fail at 35 / 6 pass when the limits are raised, and
  `VARIANCE_ABORT=` still wins.

Every existing suite still passes.

## Measured with it on a Q2 + Conch

Sunlu PETG at 250 °C, new nozzle, `counts_per_gf` 85, `abort_gf` 5000,
`max_flow` 30, `variance_gf` 45, `settled_slope_gf_s` 8, bed routine:
- **Stage 1:** limit 26, working max 22.0 mm³/s, against a slicer flow
  test's visual skip onset of 27.1 (working 23). From 27, every step's
  force ran away at 370-1,170 gf/s to the 5000 gf abort within 3-5 s. That
  is the extruder giving out; the abort only ended the runaway.
- **Stage 3** (`QMAX=22`): K 0.0527@3.3, 0.0695@5.3, 0.0575@8.5,
  0.0569@13.7, 0.0448@22, confidence 73-75.
- **On a real print:** a wall tower sliced in five bands at 3-20 mm³/s,
  printed with that table and with a fixed 0.035 from a slicer PA pattern.
  The adaptive one was at least as good in every band and better at
  20 mm³/s: the fixed seam bulged with small gaps, and the adaptive one
  stayed even. The low bands (K 0.053/0.069) showed no over-advance.

## Not changed

`QIDI/Max4` and `QIDI/Plus5` keep the hardcoded limits. Porting is the same
change to the same functions, if anyone puts a different hotend on those.
