# Soft X/Y homing taps and re-home slip recovery

`qidi_home.py`, section `[qidi_home]`. Installed 2026-12-02; version 9 runs
on every print start. Taps-only repeatability, the dry recovery and the
main-loop load have been measured on the machine (see Results, last
sections). **A real in-print slip recovery has not happened yet.**

Valve Oil only: without `_VO_PREP_XY_HOME` registered, or without QIDI's
closed-loop X/Y drivers on the servo bus, nothing is hooked.

The "What it does now" section below describes version 2; the Results
sections record each change since. Version 9 in one line: 3 taps at 2 mm/s
from 4 mm out, stopped at a summed push of 90 counts, contact where the two
drivers' fitted lines sum to 60 counts.

## Why

Valve Oil homes each of X/Y with two stall-detected touches, 65 then 55 mm/s,
and accepts them if they agree within 1 mm. Over 33 homes on 2026-12-01/02
(`SECOND_HOME` lines in klippy.log):

| | n | mean | sd | range |
|---|---|---|---|---|
| X | 16 | 0.445 mm | 0.232 | 0.18–0.78 |
| Y | 17 | 0.443 mm | 0.195 | 0.12–0.76 |

One home scatters ~0.15 mm (1σ). A slip recovery that re-homes is only as
good as the difference between two homes, so that scatter is the floor on how
well a recovered print lines up.

## What didn't work: slow stall-detected taps

First version (2026-12-02 23:40): after Valve Oil's find, tap at 5 mm/s
using the drivers' own stall signal. **The signal never fired.** The tap ran
its full 6 mm; Valve Oil's guard saw the motor end up 2.5 mm (3342 counts)
behind its command — pushed against the front frame — with no trigger. The
drivers' stall detection needs speed; at 5 mm/s and below it is blind.

## What it does now: taps sensed by position error

Per axis, inside every `G28` (Y then X, as Valve Oil orders them), after
Valve Oil's find:

1. Back off to 2.5 mm from `position_endstop`.
2. Tap toward the end at **2 mm/s**, aiming 1 mm past it, while reading both
   drivers' position error (0x39) over the servo bus, one request in flight,
   alternating drivers (~10 ms a reply).
3. The first 0.3–1.8 mm of the tap gives each driver's steady following lag.
   From 0.7 mm before the expected end, the tap stops itself (trsync, as
   Valve Oil's guard does) the moment either driver's error is 150 counts
   (0.11 mm) off its lag.
4. Fit a straight line through the reads that rose off the lag, back to zero
   error: the commanded position at contact.
5. Back off.

Three taps: the first must land within 1 mm of Valve Oil's find; the last two
must agree within 0.05 mm (provisional) or are redone, up to 3 times. Their
mean contact becomes `position_endstop`.

**The numbers behind it.** A count is 0.76 µm (51200 per 39 mm turn). After
contact each driver's error grows ~1313 counts per mm commanded — at 2 mm/s,
~26 counts per 10 ms read — so ~5 reads land on the slope before the stop.
The simulation (`tests/test_home.py`, 4 counts of noise, 10 ms replies) puts
repeated homes within 10 µm. The real noise, slope and timing are what
`QIDI_HOME_PROBE` measures first.

**Softness.** The push at the stop is ~150 counts plus ~20 ms of stopping,
~200 counts (0.15 mm) — inside half a step cycle (512 counts, where Valve
Oil's monitor starts counting slips). Something in the way before the stop
arms is caught at min(2 × stop_counts, 320) counts. `CURRENT=homing` on the
probe tries the drivers' homing current for a softer push still.

**Why print start and recovery must match.** A recovery home done any other
way than the print's start home would shift every later layer by the
difference. So G28 itself changes — both homes are the same procedure.

**The origin moves once,** by the fixed difference between Valve Oil's halt
and the fitted contact. `QIDI_HOME_TEST` reports it ("vs Valve Oil"). Check
the chute and wipe still line up after the first run.

## Slip recovery

Valve Oil's monitor, with `vo_step_loss_recovery` on, runs
`_VO_STEP_LOSS_RECOVER` on a slip mid-print. `qidi_home` replaces that
command at startup; Valve Oil's in-place correction is no longer used. Inline
in the print (the G-code stream waits, as a pause would):

save state → retract 0.8 → lower bed 2 mm → `G28 X Y` (with the taps) →
chute → `M109` at the print temperature → prime 0.8 + 1.5 mm into the chute
→ `VO_WIPE_NOZZLE_DROP` → `_VO_LEAVE_CHUTE` → back to the print's X/Y →
restore state (bed back up).

The chute, wipe and exit macros move X/Y only, and on the Max 4 Z moves the
bed, so the wiper is at the same height whatever the print height. Up to 3
recoveries per print; after that, or on any failure, the monitor pauses.
The console reports how far off the toolhead was.

## How it hooks in

No Valve Oil file is touched (GPLv3 — never copied). `G28` is QIDI's macro
(`rename_existing: G28.6245197`), which runs Valve Oil's `[homing_override]`;
that calls itself per axis while `in_script` is set. `qidi_home` wraps that
handler, found by identity, and taps only on those inner calls. A tap is a
Klipper `HomingMove` on the axis's endstop under the name `qidi_tap_x/y`, so
Valve Oil's guard (which expects a stall-detected touch) leaves it alone, and
`check_triggered` off, since this module stops it. Reads are timed on the
host at the middle of each round trip (`read_point`) and placed on the
commanded path through Klipper's step history.

## Commands

| | |
|---|---|
| `QIDI_HOME_PROBE AXIS=Y [SPEED=2] [CURRENT=run\|homing]` | one tap on a homed axis; contact, slope, noise, peak; trace CSV in `~/printer_data/qidi_pa/home/` |
| `QIDI_HOME_TEST COUNT=10` | home X/Y n times; tap spreads, offset vs Valve Oil, home-to-home sd |
| `QIDI_HOME_ENABLE VALUE=0/1` | taps off/on, saved; recovery refuses while off |
| `QIDI_SLIP_RECOVER TEST=1` | run the recovery now, idle (cold: no extrusion) |

## First runs — watched, bed clear

1. `QIDI_HOME_ENABLE VALUE=0`, then `G28 X Y` — Valve Oil's homing only.
2. `QIDI_HOME_PROBE AXIS=Y`, then `AXIS=X`. Read the noise, slopes
   (expect ~0.1 mm/mm), peak, and the resting errors before/after.
3. `QIDI_HOME_ENABLE VALUE=1`, `QIDI_HOME_TEST COUNT=10`. Set `tolerance`.
4. Home Z, `QIDI_SLIP_RECOVER TEST=1` — watch the chute trip.

## Results

### First probes, 2026-12-02 00:05 — the ends are springs

`QIDI_HOME_PROBE AXIS=Y` then `AXIS=X`, version 2 (2.5 mm approach, stop at
150 counts). Both refused to fit: the error rose only 0.09–0.10 mm per mm
commanded, where the fit expected a wall (~1). The traces
(`~/printer_data/qidi_pa/home/probe_*_20261202_*.csv`) show why:

| | rise starts | rise | Valve Oil's halt |
|---|---|---|---|
| Y tap | 0.3 mm before Valve Oil's home | ~125 counts/mm, both drivers | 0.3 mm into the spring |
| X tap | **1.4 mm** before it | ~85 (X driver) / ~135 (Y) counts/mm | 1.4 mm in |

So there is no hard contact: the carriage meets something that builds force
over more than a millimetre. Valve Oil's fast touch halts partway in.

Three more things the traces showed:

- **Cycles were lost.** The X driver's resting error went from +22 to −1939
  (−2 cycles) across the Y tap, and Valve Oil's monitor reported the Y
  driver −1 cycle after the X tap. At 150 counts the drivers are at ~85 % of
  full torque (a quarter cycle, 256 counts, is the peak), and X's rise
  started inside the steady-lag window, so the stop came at the very end of
  the travel.
- **The Y driver didn't answer for the first ~1 s of either tap.** The probe
  didn't pause Valve Oil's step-loss monitor, which polls the same bus.
- **Read noise** while moving: 3.5–6 counts (1σ).

Changes (version 3): approach 4 mm with the stop armed 2 mm before Valve
Oil's home; stop at 60 counts (~⅓ of full torque); a hinge fit with a slope
per driver over every read; resting error read before and after every tap,
a change over half a cycle fails it as a slip; the probe pauses the monitor;
pair tolerance 0.12 mm. `offset_x`/`offset_y` keep Valve Oil's origin if
wanted (X's contact is ~1.4 mm short of it).

Simulated with those springs: one tap at 2 mm/s lands within 11–23 µm (1σ)
at 4 counts of noise and 28–38 µm at 8, X the worse; 1 mm/s gives 12–22 µm
at either. A home averages two taps.

### Test runs, 2026-12-02 00:22 and 00:29 — X's end creeps, then climbs

Version 3 (onset fit). Y behaved: final-tap pairs 1–81 µm apart, most under
25. X failed 1 of 5 homes in the first run and 3 of 4 in the second, every
time with a driver "rising 0.012–0.019 mm/mm" — yet every failing tap had
reached the 60-count stop inside the 1 mm margin. Good X taps showed
0.08–0.10 mm/mm, weak ones 0.04. So X's error creeps up first (something
loading gradually before the real end — the cable chain at X+ is the
suspect) and then climbs; a straight line from the onset fits that badly,
and the onset is the least repeatable part of it. No cycle was lost on any
tap. The first X tap after Valve Oil's touch lands 50–90 µm high every time,
which is why it only checks and isn't averaged.

Version 4: **the home is where the push reaches 40 counts** (`level_counts`),
like a probe triggering at a set force. Each driver's reads on its final
climb through that level get a local straight line; the crossings are
averaged, weighted by reads × slope². A driver that never reaches the level
doesn't vote. A tap whose climb can't be read is redone up to twice, and its
trace is saved as `fail_<axis>_<time>.csv` (newest 20 kept). Slips, silent
drivers and early stops still fail at once. `find_tolerance` 1.5 mm (the
40-count point sits ~0.5 mm past the onset, so 2.5 no longer caught an
obstacle 1.6 mm short). Simulated with a creeping X end (15 counts/mm over
the last 1 mm, then the spring): taps land within 30 µm of the 40-count
point.

### Test run, 2026-12-02 00:37 — the taps hold; Valve Oil's X touch loses a cycle

Version 4, 9 homes, none failed. Final-tap pairs: X 4–70 µm, Y 2–71 µm
(roughly 20–30 µm per tap). But "frame moved" between homes was X −0.76 to
−2.03 mm, Y −0.04 to +0.87 — not the taps: each home's contact sat within
0.2 mm of Valve Oil's own home. Valve Oil's guard log shows why: **in every
X home the Y driver's resting error jumps exactly one cycle between Valve
Oil's first and second X touch** (2052→3039, 2030→3032, 2041→3044,
1003→2016), with pushes up to 1157 counts — over twice the 512-count half
cycle. The test's frame change counted steps, so lost cycles read as frame
movement. And it is real for Y: on CoreXY one driver's cycle moves Y as well
as X; X is set after Valve Oil's X touch, Y was set before it. This is
Valve Oil's homing, independent of `qidi_home`.

Version 5:
- **Y is tapped again after X** in every G28 (only when Y was tapped earlier
  in the same G28 — an X-only home leaves Y at a made-up 150 and must not be
  driven to the end). +~13 s per home. The test reports the re-tap's shift.
- **The test measures the carriage, not the steps:** each driver's position
  is its commanded position minus its resting error (Valve Oil's own
  convention), read with the monitor paused before and after every home. The
  steps-only figure is printed alongside. If the sign convention were wrong,
  the carriage figure would come out about twice the steps figure instead of
  near zero; the next run settles it.

### Test run, 2026-12-02 00:49 — a full G28 can't be compared by steps

Version 5, 5 homes, none failed. The Y re-tap moved Y +0.55, +0.46, +0.20,
+0.19 mm: after Valve Oil's X touch, Y was that far from the first Y taps.
Not whole multiples of a lost cycle (0.39 mm), so part-cycle shift or a Y
end that depends on X (the first Y taps run wherever X was left; the re-tap
always at X 388) — either way the re-tap is at a fixed place and fixes it.

"Frame moved" between full homes came out X −1.1 to −3.4 mm, Y up to 9.8 mm,
by steps and by carriage alike. Cause: `_VO_PREP_XY_HOME` switches the X/Y
motors off (`SET_STEPPER_ENABLE … enable=0`) at the start of every home; the
carriage can drift and the drivers can re-zero while they're off. The earlier
run's numbers were mostly this, not lost cycles. No step-based comparison
across a full G28 is valid on this machine; homing itself is unaffected.

Version 6: `QIDI_HOME_TEST MODE=TAPS COUNT=n` runs the Y then X tap sets n
times with no G28 between — motors on, so steps still map to the carriage —
and reports how far each pass moved the frame: the repeatability of what
sets the home. End to end, only an outside reference (a dial indicator on
the toolhead after each G28) can say.

### Taps-only repeatability, 2026-12-02 00:58 — ~25-28 um per home

`QIDI_HOME_TEST MODE=TAPS COUNT=10`, no failures, no lost cycles. A pass-to-
pass move is the difference of two independent homes, so one home's scatter
is the pass-to-pass sd / sqrt(2):

| | pass-to-pass sd | one home (1 sigma) | worst move |
|---|---|---|---|
| X, all 10 | 39 um | **28 um** | 58 um |
| Y, passes 3-10 | 35 um | **25 um** | 68 um |
| Y, passes 1-2 | +233, -248 um | — | — |

Against Valve Oil's ~150 um (1 sigma), about 6x better. A slip recovery's
misalignment is the difference of two homes: ~35-40 um (1 sigma).

**Y's end depends on where X is.** Pass 1 tapped Y with X at 368 (where
Valve Oil's X back-off had left it) and found Y 0.22 mm off the frame the
G28's re-tap had set with X at 388; pass 2, back at X 388, found the same
0.22 the other way; every pass after that, all at X 388, agreed within
~0.07. So Y's contact moves ~0.2 mm over 20 mm of X near the right end (an
angled stop, the cable chain, or gantry skew — not determined). It explains
most of the re-tap shifts of 0.19-0.55 mm, and part of Valve Oil's own Y
scatter, since it homes Y at whatever X the toolhead was left at. The G28
re-tap always runs at X 388, so the home `qidi_home` sets is consistent.
`MODE=TAPS` should start with X at 388 (its first pass is otherwise off).

### Version 7, 2026-12-02 — every tap of an axis from the same place

In a G28 the passes that set the home already run at fixed places: X taps
with Y at 33 (Y's tap back-off 3 + Valve Oil's 30 mm Y back-off), the final
Y taps with X at 388 (X's tap back-off). Now `home_taps` moves the other
axis there first, so G28, `MODE=TAPS`, `QIDI_HOME_PROBE` and slip recovery
all tap from identical places (`x_tap_y` / `y_tap_x` override them).
`MODE=TAPS` runs X then Y, the order a G28 ends with.

Safety: Valve Oil sets X and Y to a made-up 150 at the start of every home
and Klipper then calls them homed, so "homed" can't be trusted to drive an
axis somewhere. Only an axis whose taps have run since the current G28 began
is moved (`referenced`, cleared at the start of every G28). The G28's first
Y taps never move X — they run wherever X was left, and the re-tap after X
is what sets Y.

### Taps-only run, 2026-12-02 01:10, and version 8 — the summed push

Version 7 (fixed tap places): pass 1 no longer jumped (24/55 um, was 233).
All 10 passes: one home 40 um X, 39 um Y; without passes 3 and 4, 13 um X,
29 um Y. Passes 3-4 were weak fits: an X tap fitted from 3 reads of one
driver (165 um off), and Y taps decided by the Y driver alone because the X
driver never reached the level - those read 0.10-0.20 mm high. The contact
meant something different depending on which drivers voted.

Version 8: **the push is the two drivers' errors added**, the same quantity
every tap. Each driver gets a straight line over the last `window` (0.5 mm)
before the stop - ~10 reads each, never 3 - and the home is where the two
lines' sum crosses `level_counts` (60). The tap stops at a sum of
`stop_counts` (90); even if one driver takes all of it, that is about a
third of full torque. Simulated, 4 counts of noise: one tap 13 um X, 8 um Y
(1 sigma), was 23 / 11; with one driver feeling nothing, 24 / 17 um and no
bias.

### Version 8 and 9 on the machine, 2026-12-02

`QIDI_HOME_TEST MODE=TAPS`, no failures, no lost cycles:

| | one home, 1 sigma (X / Y) | worst pass-to-pass (X / Y) |
|---|---|---|
| Version 8, 10 passes | 22 / 15 um | 49 / 32 um |
| Version 9, 5 passes | 4 / 8 um | 12 / 17 um |

Version 9 changed two things:

- **The bus sampler is event-driven.** Each reply sends the next request,
  and a timer only covers a missing reply. Polling every 1 ms had kept the
  main loop 46% busy during taps. Load during taps fell from 0.49-0.50 to
  0.44 (peak 0.70 -> 0.63).
- **The recovery report reads Valve Oil's monitor (`slipped_cycles`).**
  Comparing step counts across the `G28` is invalid (motors off), and on a
  run with no slip it reported -0.77 / +0.73 mm.

Dry recovery (`QIDI_SLIP_RECOVER TEST=1`): 56 s, back to the starting
position.

Released publicly as `qidi-max4-v1.3.0`, with the taps gated on Valve Oil
being installed.
