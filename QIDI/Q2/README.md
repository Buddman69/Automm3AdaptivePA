# QIDI Q2 — automatic flow + pressure-advance calibration

**This is free, and I build it in my own time.** If it has saved you an
afternoon of test prints, any help means I can keep these free science
experiments going:

- **Amazon gift list** — <https://www.amazon.com.au/hz/wishlist/ls/2ZFL750GMOMU1?ref_=wl_share>
- **Controllers wanted for teardown** — DualSense, DualSense Edge, Xbox Elite
  Series 2 and Xbox Series X controllers, working or not. They are taken apart
  for reverse engineering and do not come back, so dead or drifting ones are
  perfect.
- **Get in touch on Discord: `buddman69`** — about controllers, a bug, results
  from your printer, or anything else. That is the quickest way to reach me.

---

> ## ⚠ UNTESTED ON A Q2
>
> Every Q2 value here was read out of QIDI's own firmware and verified against
> two releases — but **nothing in this folder has ever run on a Q2.** It has
> only been run on an X-Max 4.
>
> The load cell, extruder and toolhead firmware are identical between the two
> machines. The bed, the park position and the wiper are not, and those are
> what move a hot nozzle around.
>
> **First run watched, with your hand near the power switch.** Do the dry run
> first — it heats nothing and moves nothing.
>
> ## Two builds — pick the one for your firmware
>
> | Your Q2 runs | Release | Download |
> |---|---|---|
> | QIDI firmware `01.01.03.04` (or `01.01.02.04` and newer) | `qidi-q2-v1.4.1-qidi-fw` | `QIDI-Q2-Calibration-Installer-QIDI-FW-01.01.03.04-v1.4.1.exe` |
> | QIDI firmware `1.1.1` | `qidi-q2-v1.0.1-qidi-fw-1.1.1` | `QIDI-Q2-Calibration-Installer-QIDI-FW-1.1.1-v1.0.1.exe` |
>
> Both are **pre-releases, untested by me** — I do not have a Q2 to run them on.
>
> In `QIDI_UPDATE` the 1.1.1 build is listed as `1.0.1-qidi-fw-1.1.1`, below the
> older `1.2.3` (the list is sorted by version number). On 1.1.1 pick
> `1.0.1-qidi-fw-1.1.1` - 1.2.3 and earlier stop at `read_origin_data`.
>
> **On 1.1.1** the load cell's driver has no `read_origin_data()`, which every
> earlier version needed, so runs stopped at once with
> `flow_ramp: read_origin_data is not callable`. This version reads the cell
> through the raw path the PA stage already used (`query_cs1237_read`, the
> median of three replies so a torn one is outvoted) wherever that call is
> missing. The modules are the same in both builds; the 1.1.1 installer only
> differs in its login (`mks`, see Install).

---

## Why a Q2 build at all

The toolhead is the same. The machine around it is not.

Verified against QIDI's 2026-01 GitHub release **and** the `01.01.02.04`
(2026-08-05) firmware package, and re-checked on 2026-12-08 against `1.1.1` and
the current `01.01.03.04`: park, wiper, bed, chute macro and `max_temp` (375)
are unchanged in all of them.

| | Q2 | X-Max 4 |
|---|---|---|
| `[probe_air]` | `c_sensor`, `THR:PB3`/`PB4`, `voltage 4.95`, `delta_v 0.08` | **identical** |
| Extruder | `gear_ratio 1517:170`; `rotation_distance 53.7`, **53 from `01.01.03.04`** | `53.7`, `1517:170` |
| Extrusion guards | 5000 / 500 / 1000 — all disabled | **identical** |
| Toolhead firmware | `THR_02.02.01.08` | **byte-identical** |
| **Nozzle** | **0.4** | 0.6 |
| **Bed** | **275 × 295 × 265** | 390 × 390 |
| **Park / trash** | **X85 Y287.5** | X135 Y403 |
| **Wiper** | **X95 – X115** | X143 – X162 |
| **`_km_globals`** | **absent** | present |

That last row is the one that matters most. On the X-Max 4 the modules read
`park_x` from `[gcode_macro _km_globals]`. The Q2 has no such macro, so
the Q2 modules **hardcode** the park (X85) and the wiper offsets (+10/+30)
rather than fall back to the X-Max 4's 135, which would put the wipe most of
the way across a 275 mm bed, dragging a hot, extruding nozzle over the build
surface. They are not config options: `qidi_calibration_q2.cfg` shows them as
comments only, because Klipper refuses to start on an option no module reads.

---

## Install

Download the installer for your firmware (table at the top) from the
[Releases](https://github.com/Buddman69/Automm3AdaptivePA/releases) page and
double-click it. Nothing else is needed: no Python, no SSH client, no
terminal.

(It is not in the repository itself — it is a ~15 MB binary rebuilt on every
change, and committing it would bloat the history. The source it is built
from is everything else in this folder.)

It carries the Q2 settings; the X-Max 4 installer does not, and the two are
not interchangeable.

It finds the printer on your network, asks for the login, copies the modules,
installs `qidi_calibration_q2.cfg` and adds one `[include]` line to
`printer.cfg`. The login defaults:

| Build | user | password |
|---|---|---|
| `01.01.03.04` | `qidi` | `qiditech` |
| `1.1.1` | `mks` | `makerbase` — **not confirmed on a Q2.** If it is refused, use the password you log in with. |

From a terminal instead:

```bash
./install.sh <printer-ip>
```

It picks up the `.cfg` sitting beside it automatically.

---

## The load-cell scale - leave it at stock

`counts_per_gf` in `qidi_calibration_q2.cfg` is set to **201**, measured on one
Q2 across 15 points from 8.5 gf to 2063 gf. **Leave it there.** Measuring your
own is a last resort: only when a run's numbers are still implausible after
everything in Troubleshooting checks out. A different hotend is the exception: see
"A different hotend" below. Cells do vary (the X-Max 4's
measured 182.96, 11% apart), but a home measurement is easy to get wrong, and a
wrong figure skews every force reading and the abort with it.

QIDI has disabled every extrusion guard Klipper provides, so the force abort is
the only overload protection this printer has, and it depends on this figure.
If you do measure it, use the main README's method and set it in **both**
sections — they abort independently.

**Why 201 and not the 205 a full-range fit gives:** the measured slope drifts
from ~208 mid-range to ~200 at the top, and the abort lives at the top.
Configuring low makes the abort fire early, which is the safe direction.
Configuring high makes it fire late.

**The wizard asks for it too**, on its last screen before the review, starting
at 201. Leave it there and press *Use this*. A value in
`qidi_calibration_q2.cfg` that differs from 201 is offered as a button.
Whatever is picked is used for that run only.

If you leave it at the shipped 201 and your cell is really 205, the 1650 gf
abort fires at about 1618 gf — early, harmless. The dangerous direction is a
cell reading *lower* than configured.

---

## A different hotend (Phaetus Conch)

**The scale above is for QIDI's stock hotend only.** The strain gauge is
part of the hotend, so a hotend swap brings a new load cell, and 201 no
longer describes it. A Phaetus Conch on a Q2 reads **85.6 counts/gf**: 10
points from 65 to 1608 g against a kitchen scale, drift-corrected fit,
R² 0.99996. The stock hotend's cell on the same printer, measured the same
way, read 178.76.

Left at 201 on a Conch, every force reads 2.35× low and the abort fires 2.35×
late. So after a hotend swap, measuring is not a last resort: use the main
README's method, and use the number in both the `.cfg` and the wizard's
scale screen.

The Conch also needs far more force for the same flow. PETG at 250 °C read
~900 gf at 5 mm³/s, ~2,300 at 15, ~4,050 at 25 and ~4,570 at 26. The
default 1650 gf abort would stop Stage 1 near 11 mm³/s, below what that
filament prints at. Settings used on a Q2 + Conch (set each in every section
the `.cfg` comments name):

```ini
counts_per_gf: 85        # measured 85.6, rounded down
abort_gf: 5000
max_flow: 30             # Phaetus rates the Conch at 33 mm3/s
variance_gf: 45
settled_slope_gf_s: 8
```

- `abort_gf: 5000` lets Stage 1 reach the extruder's real limit. Past it,
  the force runs away (370-1,170 gf/s) and the abort ends the run within
  3-5 s.
- `variance_gf` / `settled_slope_gf_s` come from a Stage 1 run checked
  against a filament motion sensor. Steps that did not slip reached 36.6 gf
  sd and 5.5 gf/s of drift, which fail the defaults of 35 and 6.

Results with these settings, Sunlu PETG at 250 °C on a new nozzle:
- **Stage 1:** limit 26, working max 22.0 mm³/s. Orca's flow test showed
  the extruder skipping from 27.1 (working 23).
- **Stage 3** (`QIDI_AUTO_CALIBRATE_BED TEMP=250 QMAX=22`): K 0.0527 at
  3.3 mm³/s, 0.0695 at 5.3, 0.0575 at 8.5, 0.0569 at 13.7 and 0.0448 at 22.
- **On a print:** a wall tower sliced in five bands at 3-20 mm³/s, printed
  with that table and with a fixed 0.035 from Orca's PA pattern. The table
  was at least as good in every band, and better at 20 mm³/s, where the
  fixed-PA seam bulged and the adaptive one stayed even.

Other hotends with their own load cell need the same steps: measure
`counts_per_gf`, then set `abort_gf` and `max_flow` from the hotend's
rating.

---

## Running it

Everything happens in the printer's web console — a browser at its address, or
OrcaSlicer's Device tab, which is the same page.

```gcode
QIDI_CALIBRATE DRY=1
```

The dialog asks **where to run it** first — the middle of the bed (the default,
and recommended) or over the purge chute — then temperature, nozzle, geometry,
precision, flow points and the load-cell scale. Click through, and the dry run
prints the plan without heating. Then the real thing, watched:

```gcode
QIDI_CALIBRATE
```

See "Updating" and "Troubleshooting" below for what to do after an update,
and for what to check if a run behaves oddly.

### Bed or purge chute

**Run it in the middle of the bed: the default, and the recommended way.**
Over the purge chute the measurement cannot be done properly: it leaves a
slight blob on the end of the nozzle, and that blob puts an error into the
force reading. The extrusion amounts cannot be reduced to stop the blob; they
are what the measurement needs. At bed centre the bed is lowered clear first
(to Z200 on the Q2) and nothing is printed on it. Underneath, the bed runs `QIDI_AUTO_CALIBRATE_BED` and the chute
`QIDI_AUTO_CALIBRATE`: same measurements, same output.

`QIDI_CALIBRATE_BED` is the same dialog without the where question, and
`QIDI_CALIBRATE LOCATION=CHUTE` skips it the other way. First time on the bed,
run `QIDI_BED_PREPARE` on its own (motion only, no heat) to see the bed drop
before trusting the rest of the chain. See `CHANGELOG/2026-09-22-bed-routine.md`.

---

## Updating

`QIDI_UPDATE` in the printer's own web console fetches new releases from this
repo directly — no terminal, no re-running the installer:

```gcode
QIDI_UPDATE
```

It asks release → confirm as a dialog, the same mechanism as `QIDI_CALIBRATE`.
Nothing is swapped onto the live files until the new version has downloaded,
compiled, and test-imported in a subprocess — a file that would stop Klipper
starting is refused before it ever reaches `klippy/extras`. `QIDI_UPDATE
ROLLBACK=1` restores the files from before the last install if something
still needs undoing.

**After any update, restart Klipper with a real power cycle — the actual
switch, off and on — not `FIRMWARE_RESTART` or Fluidd's "Restart Klipper"
button.** Neither of those ever exits and restarts Klipper's own process;
both just reinitialize objects inside the same already-running Python
program, so every module that was already loaded — which after your first
install is everything, including `qidi_update.py` itself — keeps running its
OLD code no matter how many times you press them, because the file on disk
changed but Python's copy in memory did not. Only a genuine process respawn
picks up the new code. A command this update adds for the very first time
(never loaded before) can still register on a plain restart; the risk is
specifically for files that already existed.

**The first time you ever run `QIDI_UPDATE` on this Q2, run it twice**, with
a real power cycle in between:

1. Run `QIDI_UPDATE` — installs the chosen release using whatever
   `qidi_update.py` is already on the printer.
2. **Power cycle** — off and on at the switch.
3. Run `QIDI_UPDATE` again — this time the *newly installed* update script
   runs, which is what actually guarantees every file and `printer.cfg`
   section the release ships gets applied, including any brand-new command.

Once that first round trip is done, later updates that only change existing
commands need just one `QIDI_UPDATE` plus one power cycle. An update whose
release notes mention a brand-new command name is worth treating as "first
time" again, for the reason above.

---

## What is in this folder

| | |
|---|---|
| `QIDI-Q2-Calibration-Installer.exe` | the installer, Q2 settings bundled in |
| `qidi_calibration_q2.cfg` | those settings, readable, with the reasoning |
| `Stock firmware/QIDI_Q2-main` | QIDI's 2026-01 GPL source release |
| `Stock firmware/01.01.02.04 (current…)` | configs and MCU binaries from the current firmware |

The stock firmware is reference material — it is where every Q2 number above
came from, and it is worth keeping so the next person can check them rather
than trust them.

---

## Licence

PolyForm Strict 1.0.0 — see `LICENSE.md` alongside the modules. Free for
personal and noncommercial use; commercial use requires a paid annual licence.

---

## Troubleshooting

**Console shows `flow_ramp: read_origin_data is not callable`** — you are on
firmware 1.1.1 with a version from before the 1.1.1 build. That build reads
the load cell another way where that call is missing: install it (table at
the top). If it still appears on that build, the driver offers neither read path -
please send the console output.

**Want to type numbers instead of clicking through the dialog** — Fluidd's
prompts are buttons only; there's no text-input verb a Klipper macro can use,
so this isn't fixable short of a full slicer-side integration. The closest
equivalent is typing values as parameters on the command itself, which skips
straight to the review screen with nothing left to click but START:

```gcode
QIDI_CALIBRATE LOCATION=BED TEMP=275 NOZZLE=0.4 LAYER=0.20 WIDTH=0.42 BLOCKS=12 POINTS=5
```

Any parameter you omit still shows up as a normal dialog screen. Giving
`NOZZLE=` alone seeds the geometry screen's numbers but still shows it for
confirmation; giving `LAYER=` and `WIDTH=` together is what actually skips
it. Same parameters work on `QIDI_CALIBRATE_BED`.

**`QIDI_UPDATE` says it installed, but the new command isn't there** — see
"Updating" above. This is almost always the module-cache gap: run
`QIDI_UPDATE` once more, power cycle (not `FIRMWARE_RESTART`), then run it a
second time.

**Purge chute fills up / gets blobby, or chute numbers look off** — run it in
the middle of the bed (`QIDI_CALIBRATE_BED`). Over the chute a slight blob on
the end of the nozzle skews the force reading, and the extrusion amounts cannot
be cut to prevent it. See "Bed or purge chute" above.

**Run aborts citing force variance / possible slip** — the deliberate
slip-detection safety abort (`SAFETY.md`, rule 2), not a bug. Check the
filament isn't snagged at the spool, the drive gear isn't slipping, and the
nozzle isn't partially clogged before retrying.

**Load cell doesn't move enough during `QIDI_CS_READ`** — run it twice: once
without touching the nozzle, once pressing it by hand. The two readings
should differ by at least 500 gf. If they don't, stop — something is wrong
with the sensor path, not the calibration.

**PA / max-flow numbers look implausible** — check that `LAYER`/`WIDTH`/`NOZZLE`
match what you actually slice with, that the calibration temperature matches
the filament, and that it ran in the middle of the bed rather than over the
chute. Only if all of that is right, consider the load-cell scale. That is a
last resort: see [The load-cell scale - leave it at stock](#the-load-cell-scale---leave-it-at-stock) above.
