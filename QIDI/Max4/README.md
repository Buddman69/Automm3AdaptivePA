# QIDI automatic flow + pressure-advance calibration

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

Measures **max volumetric flow** and an **adaptive pressure-advance table** using
the printer's own toolhead load cell — the one QIDI ships for bed probing and
nothing else. A few minutes, ~2 g of filament, and it prints values ready to
paste into OrcaSlicer.

No test prints. No eyeballing a PA tower.

Built and verified on a **QIDI X-Max 4**.

---

## Install

### Windows — run the installer

There are **two builds**. Pick the one for the firmware your printer runs:

| Your Max 4 runs | Release | Download |
|---|---|---|
| QIDI's own firmware, `01.01.07.02` | `qidi-max4-v1.4.0-qidi-fw` | `QIDI-Max4-Calibration-Installer-QIDI-FW-01.01.07.02-v1.4.0.exe` |
| [Valve Oil](https://github.com/thelegendtubaguy/Valve-Oil) `26.12.03.2` | `qidi-max4-v1.4.0-valve-oil` | `QIDI-Max4-Calibration-Installer-Valve-Oil-26.12.03.2-v1.4.0.exe` |

Both are on the
[Releases](https://github.com/Buddman69/Automm3AdaptivePA/releases) page.
**Never installed Valve Oil? Then it is QIDI's firmware.** The calibration
itself is identical in both. The Valve Oil build adds the two modules that only
do anything on Valve Oil (soft X/Y homing and the deeper step queue, below), and
it refuses a printer without Valve Oil's Klipper before changing anything.

Double-click it. Nothing else is needed: no Python, no SSH client, no terminal.

(It is not in the repository itself — it is a ~15 MB binary rebuilt on every
change, and committing it would bloat the history. The source it is built
from is everything else in this folder.)

It will:

1. **Find your printer.** It offers to scan your network for it — the address is
   whatever your router handed out, so it is different on every machine and can
   change. You can also type it in.
2. **Ask for the login.** The QIDI defaults are filled in; press Enter to accept.
   ```
   user     qidi
   password qiditech
   ```
3. Copy the modules, edit `printer.cfg`, remove anything an older version left
   behind, and restart Klipper.

It does **not** need administrator rights and does not ask for them — it writes
only to the printer, over SSH.

**Running [Valve Oil](https://github.com/thelegendtubaguy/Valve-Oil)?** It
installs its own Klipper beside QIDI's, and falls back to QIDI's if its own
can't start. The installer puts the modules into both (`~/klipper` and
`~/vo-klipper`). `QIDI_UPDATE` updates only the Klipper that is running. So
after installing or updating Valve Oil, run the installer again. On Valve Oil
this release also adds soft X/Y homing and re-home slip recovery; see
[Soft X/Y homing](#soft-xy-homing-and-slip-recovery-valve-oil-only) below.

To rebuild it from source: `.\build_exe.ps1 -Build qidi` or `.\build_exe.ps1 -Build valve-oil`.

### macOS, Linux, or from a terminal

```bash
./install.sh 192.168.1.132
```

Needs `bash`, `ssh` and `curl`. You are asked for the SSH password **once**,
with the same defaults as above.

Options:

| Flag | Effect |
|---|---|
| `--dry-run` | Show what would change. Touches nothing. |
| `--diagnostics` | Also install the read-only sensor probes |
| `--keep-old` | Keep modules superseded by this version (they are removed by default) |
| `--clean-logs` | Also delete the printer's rotated logs. Live logs are kept. |

The installer backs up `printer.cfg` (timestamped, on the printer) before any
edit, and inserts its sections **above** the `#*# SAVE_CONFIG` marker — Klipper
rewrites everything below that line, so anything placed after it is destroyed on
the next save.

It finishes with a service restart followed by a firmware restart. Both are
needed: Klipper caches imported modules, so a plain `RESTART` will not pick up a
new or edited extra.

**That is the only time you touch the installer.** Everything after this happens
in the printer's own web interface.

---

## Running it

Open the printer's web page — in a browser at its IP, or **OrcaSlicer's Device
tab**, which is the same page — and type into the console:

```gcode
QIDI_CALIBRATE
```

A dialog appears and asks, one screen at a time: **where to run it** (the
middle of the bed, the default and recommended, or over the purge chute),
temperature, nozzle, layer height
and line width, precision, how many flow points, **the load-cell scale**, and a
final review. **Nothing heats or moves until you press START.**

**On Valve Oil 26.12.06 and later** the printer's address opens Valve Oil UI,
which cannot show these dialogs. Use Fluidd instead, at
`http://<printer-ip>/fluidd/`.

The temperature screen **starts from whatever the printer already has set** and
steps from there in ±1, ±5 and ±20 °C, up to 370 °C. So the normal flow is: set your filament's
temperature as usual, run `QIDI_CALIBRATE`, and press *Use this*. If the printer
is cold it starts at 275 °C — settable as `default_temp` under
`[qidi_cal_wizard]`.

Layer height and line width work the same way, stepping in ±0.01 and ±0.04 mm
from the defaults for whichever nozzle you pick. (Fluidd's dialogs have no text
box — every value is a button — which is why they are steppers rather than
fields.)

**Where. Run it in the middle of the bed: the default, and the recommended
way.** Over the purge chute the measurement cannot be done properly: it leaves
a slight blob on the end of the nozzle, and that blob puts an error into the
force reading. The extrusion amounts cannot be reduced to stop the blob; they
are what the measurement needs. At bed centre the bed is lowered clear first
and nothing is printed on it. The chute option is still there, but expect
less accurate numbers from it.

**The load-cell scale** is the last question before the review. It starts at
this build's stock value, **182.96 counts/gf**. **Leave it there and press *Use
this*.** Changing it is a last resort: see
[Counts per gram (last resort)](#counts-per-gram-last-resort). If `printer.cfg` holds a
different value, a button offers it. Whatever is picked is used for that run
only, for every force reading and the 1650 gf abort.

### Or type it directly

The wizard is a convenience, not the only route. Everything it asks can be given
on the command line, and anything pre-seeded skips its question:

```gcode
QIDI_CALIBRATE LAYER=0.18 WIDTH=0.65
QIDI_CALIBRATE TEMP=265 POINTS=7
QIDI_AUTO_CALIBRATE_BED TEMP=265 BLOCKS=20 POINTS=7
```

### What it does

```
0  G28 if not already homed
1  heat to temperature
2  max volumetric flow search
3  wipe
4  build the flow points          (pure maths, no motion)
5  measure PA at each flow point
6  wipe
7  build the Orca table
8  heater off
9  wait for 170 C, then wipe again
10 air filtration off
```

**The nozzle stays hot from step 1 to step 8.** Nothing in the middle switches
it off — each stage could shut the machine down at the end of its own run, and
one of them used to, which left the PA measurement extruding into a cooling
nozzle. Whichever routine you start owns the shutdown, and it happens last.

**Step 0 is also the load-cell check.** Z homes through the load cell, so a home
proves end-to-end that the cell responds to force: a cell stuck triggered makes
Klipper refuse before moving, and a dead one never triggers and errors out. It
is skipped when the machine is already homed, because that home already proved
it. What it does *not* prove is the scale — see below.

**Step 9** exists because the nozzle keeps oozing as the melt depressurises after
shutdown, and that sag sets hard on the tip. 170 °C is below where the melt flows
freely but while a bead is still soft enough to scrape off. Wiping hot smears it;
wiping cold will not shift it.

### Bed or purge chute

`QIDI_CALIBRATE` asks; the middle of the bed is the default and the
recommended choice. The chute leaves a slight blob on the end of the nozzle
that puts an error into the reading, and the extrusion amounts can't be cut to
avoid it (see **Where** above). Underneath, the bed runs
`QIDI_AUTO_CALIBRATE_BED` and the chute runs `QIDI_AUTO_CALIBRATE` — the same
measurements and the same output, only where the nozzle sits differs.

`QIDI_CALIBRATE_BED` is the same dialog without the where question:

```gcode
QIDI_CALIBRATE_BED
```

### Options

| Parameter | Default | What it does |
|---|---|---|
| `DRY=1` | – | Print the plan, change nothing |
| `TEMP=` | 275 | Nozzle temperature, up to 370 °C |
| `BLOCKS=` | 12 | Square-wave blocks per flow point — **precision** |
| `AMP=` | 0.5 | Square-wave amplitude as a fraction of v_E |
| `POINTS=` | 5 | Number of flow points |
| `LAYER=` `WIDTH=` | from config | Line geometry the table is built for |
| `COUNTS_PER_GF=` | 182.96 | Load-cell scale for this run only. Last resort: leave it out |
| `LOCATION=` | `BED` | `BED` or `CHUTE` — `QIDI_CALIBRATE` only |
| `SKIP_FLOW=1` | – | Reuse the last max-flow result, measure PA only |
| `HOME=` | auto | `1` homes even if already homed, `0` skips it |

`DRY`, `TEMP`, `BLOCKS`, `POINTS`, `LAYER`, `WIDTH` and `COUNTS_PER_GF` work
on `QIDI_CALIBRATE` and on both `QIDI_AUTO_CALIBRATE` commands. `AMP`,
`SKIP_FLOW` and `HOME` are `QIDI_AUTO_CALIBRATE` only.

**On `BLOCKS`:** precision comes from transition count and it averages down
cleanly. At `BLOCKS=3` two runs were 21% apart; at `BLOCKS=12` four runs had a
standard deviation of 4.9%, matching the within-run standard error of 5.5% — so
there is no hidden between-run drift and more blocks keeps helping. **Do not go
below 12.**

**On `AMP`:** raising it from 0.25 to 0.5 improved precision at every flow point
(mean MAD/K 48% → 35%) and *lowered* the measured K by up to 29%. That is not
noise — noise inflates apparent K, worst where the force step is smallest, so the
larger amplitude is the more honest measurement.

---

## Before you calibrate — read this

### Counts per gram (last resort)

**Leave this at the shipped value.** Measuring your own counts per gram is a
last resort: only when a run's numbers are still implausible after everything
in Troubleshooting checks out (filament, temperature, `LAYER`/`WIDTH`/`NOZZLE`,
the run done on the bed, and the `QIDI_CS_READ` press test).

The load cell reports **counts**. Converting to grams-force needs a scale
factor. The shipped **182.96 counts/gf** was measured on one X-Max 4
against a scale, linear to 0.09% over 614–2175 gf. Cells do vary, so it is not a constant of the
design, but a home measurement is easy to get wrong (see step 3 below), and a
wrong figure skews every force reading and the abort with it.

Homing checks that the cell *responds*. Nothing checks that it is *scaled*: a
cell reading 2× would home perfectly and then make every force number, and the
abort threshold, wrong by 2×.

This matters because of what sits underneath:

```
max_extrude_only_velocity = 5000     (Klipper default 50)
max_extrude_cross_section = 500      (default ~1.44 for a 0.6 nozzle)
```

QIDI has disabled every extrusion guard Klipper normally provides. 5000 mm/s of
filament is about 12,000 mm³/s — roughly 400× any real flow. **Klipper will raise
no error at any flow this can command.** The force abort is not a backup; it is
the only protection there is, and it means nothing numerically until counts/gf is
right for your machine.

To measure it:

1. Cold, no motion. `QIDI_CS_READ SECONDS=10` and note the resting counts.
2. Press the nozzle down onto a digital kitchen scale at a fixed Z.
3. Record the scale reading and the counts **together** — a wedge creeps tens of
   grams in under a minute, so they must be read at the same moment.
4. Repeat at four or five loads across a few hundred to ~1500 gf.
5. Fit counts against gf. Use the **loaded** points only; an unloaded zero taken
   minutes earlier will drag the fit, because the baseline wanders 1–1.6 gf/min.

**For one run**, enter it on the wizard's load-cell scale screen; it is used for
that run and nothing is saved.

**To make it the default**, put it in `printer.cfg`, in **all four** sections —
each stage aborts on force independently, and a value in only some of them
leaves the others running on the stock figure. The wizard then offers it as a
button:

```ini
[qidi_flow_ramp]
counts_per_gf: 182.96      # <- yours

[qidi_pa_measure]
counts_per_gf: 182.96      # <- the same number

[qidi_flow_bed_search]
counts_per_gf: 182.96

[qidi_pa_bed_measure]
counts_per_gf: 182.96
```

Everything is differential — the code always compares against a fresh tare, never
an absolute count. An absolute count means nothing.

### First run

Do these in order, in the console.

```gcode
QIDI_CS_READ SECONDS=10
```

Press the nozzle by hand while it runs. **The value must move.** This proves the
load cell is reachable before anything heats. If it does not move, stop —
nothing below is safe.

(`QIDI_CS_READ` comes with the diagnostic tools. The Windows installer offers
them and defaults to yes; `install.sh` needs `--diagnostics`. If the command is
not found, that is why.)

Leave the load-cell scale at its stock value (see [Counts per gram (last resort)](#counts-per-gram-last-resort)). Then:

```gcode
QIDI_CALIBRATE
```

and choose **Dry run** on the last screen — or run `QIDI_CALIBRATE DRY=1`, which
makes the dry run the default button. Either prints the plan and heats nothing.

Only then run it for real — **watched, with the machine in front of you**, with
filament loaded and the bed clear (or the purge chute, if you chose it).

---

## The output

```
Buddman69's Auto Test Results
Copy and paste the following into Orca

max mm3 =
19.5mm3

PA Centre Value =
K=0.0236

Adaptive PA Values =
0.0349,2.92,500
0.0286,4.70,500
...
```

In Orca, **Filament → Advanced**:

| Field | Value |
|---|---|
| Pressure advance | the **PA Centre Value** |
| Enable adaptive pressure advance | on |
| Adaptive pressure advance measurements | the **Adaptive PA Values** block |

Column order is `PA, flow (mm³/s), acceleration` — read off a populated stock
Orca profile, not guessed. Each flow appears twice at two accelerations with the
same K, because that is what the measurement found: K varies with flow (1.72:1
across the range on ASA-CF) and does not vary with acceleration (bounded to
±16%, against t = 5.9 for flow).

**The table is valid only for the layer height and line width it was generated
for.** `v_E` depends only on volumetric flow, so the flow axis transfers between
profiles — but the geometry is recorded with the table, and changing layer height
or line width means regenerating it.

---

## Safety

- First run of anything that heats or moves is **watched, over the bed or chute,
  with you at the machine**.
- Aborts are **magnitude** comparisons. Melt pressure reads *negative* — it pushes
  the hotend down, opposite to a bed press — and an early version compared a
  signed value against a positive limit, so its ceiling could never have fired.
  Check any new force comparison for this.
- Never touch `cs1237_setup_home`. That is the Z probe's endstop path
  (`threshold`, `trsync_oid`), and it is how bed levelling gets broken.
- Every module converts an unexpected exception into a clean command error.
  Klipper treats an unhandled exception in a G-code command as an internal error
  and shuts down **every MCU** — that happened once during development and took a
  firmware restart to clear.

---

## Licence

PolyForm Strict 1.0.0 — see [LICENSE.md](LICENSE.md).

Free for personal and noncommercial use. **Commercial use requires a paid annual
licence** — contact the author.

Strict permits use, not redistribution or derivative works. You may adapt your
own copy to your own printer — LICENSE.md grants that explicitly — but not pass
a modified copy on.

The shipped modules import only the Python standard library.

---

### A note on antivirus

Windows SmartScreen and some antivirus products flag unsigned executables on
sight, because a freshly built, uncommon, unsigned program is exactly what they
are tuned to notice. Nothing in the build can prevent that - only a code-signing
certificate would, and that is a paid, per-year thing.

If SmartScreen blocks it: **More info** then **Run anyway**.

The installer deliberately does *not* ask for administrator rights. It has no
need of them - it writes over SSH to the printer and touches nothing on the PC
outside its own temporary folder - and asking would not make any scanner happier.

The source is here to read, and `install.sh` does the same job without an
executable at all if you would rather.

---

## Troubleshooting

**Purge chute fills up / gets blobby, or chute numbers look off** — run it in
the middle of the bed, the default. Over the chute a slight blob on the end of
the nozzle skews the force reading, and the extrusion amounts cannot be cut to
prevent it. See "Bed or purge chute" above.

**Run aborts citing force variance / possible slip** — this is the
deliberate slip-detection safety abort (see Safety above), not a bug.
Before retrying, check the filament isn't snagged at the spool, the drive
gear isn't slipping, and the nozzle isn't partially clogged.

**Load cell doesn't move enough during `QIDI_CS_READ`** — run it twice:
once without touching the nozzle, once pressing it by hand. The two should
differ by **at least 500 gf**. If they don't, stop - see "First run" above.

**PA / max-flow numbers look implausible** — check that `LAYER`/`WIDTH`/`NOZZLE`
match what you actually slice with, that the calibration temperature matches
the filament, and that it ran in the middle of the bed rather than over the
chute. Only if all of that is right, consider the load-cell scale. That is a
last resort: see [Counts per gram (last resort)](#counts-per-gram-last-resort).

---

## Soft X/Y homing and slip recovery (Valve Oil only)

`qidi_home.py`, section `[qidi_home]`, in the **Valve Oil build** only. **It
only does anything on a Max 4 running
[Valve Oil](https://github.com/thelegendtubaguy/Valve-Oil)** with QIDI's closed-loop X/Y
servos. Without Valve Oil's homing it hooks nothing, and homing is exactly as
before. It is **on by default** wherever Valve Oil is found.

### What it changes

**Every `G28` that homes X or Y.** Valve Oil's own find runs as before (two
fast stall-detected touches). Then each axis is tapped **three more times at
2 mm/s**, and the home is set from those taps:

- **Contact is sensed by position error.** The servos' stall signal never
  fires at slow speed, so each tap reads both drivers' position error over the
  servo bus and stops itself once the push builds. The push it stops at is
  about a third of the drivers' torque.
- **The ends of the axes are springs, not hard stops.** The error rises over
  more than a millimetre. The home is where the two drivers' combined push
  reaches a set level, fitted from the reads, like a probe triggering at a set
  force.
- **Y is tapped again after X.** Valve Oil's X touch knocks the Y driver one
  step cycle on this machine, and Y's end moves slightly with X. So Y is
  always re-tapped with X in the same place.

| | one home, 1 sigma |
|---|---|
| Valve Oil's own homing | ~150 um |
| with the taps | 4-22 um (X), 8-15 um (Y) |

It adds about 30-40 s to every X/Y home.

**Slip recovery.** With Valve Oil's step-loss monitor and recovery on, a slip
mid-print normally corrects the position in place by the counted step cycles.
`qidi_home` replaces that with a re-home:

1. retract
2. lower the bed 2 mm
3. home X/Y with the taps
4. move to the chute
5. reheat to the print temperature
6. prime and wipe
7. return to the print and carry on

Because it homes exactly the way the print started, the recovered origin
matches the one the print began on, to within a few hundredths of a mm. Up to
3 recoveries per print; after that, or if anything fails, Valve Oil's monitor
pauses the print as normal.

**Resume after a slip pause homes too.** From Valve Oil 26.11.30.1, pressing
Resume on a print the monitor paused for a slip runs `G28 X Y` first, and that
home runs the taps like any other.

### Turning it on, checking it, turning it off

Valve Oil's monitor and recovery must be on for slip recovery:

```gcode
SAVE_VARIABLE VARIABLE=vo_step_loss_monitor VALUE=1
SAVE_VARIABLE VARIABLE=vo_step_loss_recovery VALUE=1
```

| Command | What |
|---|---|
| `QIDI_HOME_ENABLE` | says whether the taps are on and hooked |
| `QIDI_HOME_ENABLE VALUE=0` / `VALUE=1` | taps off / on (saved). Off also hands slip handling back to Valve Oil's monitor, which then pauses |
| `QIDI_HOME_PROBE AXIS=X` (or `Y`) | one tap with its numbers: contact, slopes, noise. A trace is saved to `~/printer_data/qidi_pa/home/` |
| `QIDI_HOME_TEST MODE=TAPS COUNT=5` | repeatability: runs the tap sets 5 times with no `G28` between |
| `QIDI_SLIP_RECOVER TEST=1` | runs the recovery now, idle (cold: no extrusion) |

**The first time, watch it with the bed clear.** Run `G28`, then
`QIDI_HOME_TEST MODE=TAPS COUNT=5`. The thresholds were measured on one
Max 4. If a home fails with a `qidi_home:` error, paste it into an issue, and
use `QIDI_HOME_ENABLE VALUE=0` to print meanwhile.

**The origin moves once**, by up to about 1.5 mm on X. The taps set the home
where the frame actually is, not where Valve Oil's fast touch happened to
stop. Check that the purge chute and wiper still line up after the first
home.

Design notes and every measurement behind it: [HOMING_DESIGN.md](HOMING_DESIGN.md).

## Deeper step queue (Valve Oil's Klipper)

`qidi_step_queue.py`, section `[qidi_step_queue]`, in the **Valve Oil build**
only.

**The problem.** Valve Oil's Klipper is Klipper 0.14, which generates motor
steps only **0.45-0.70 s** ahead of the print. QIDI's older Klipper generates
them 1-2 s ahead. If Klipper's main loop stalls for longer than that, the
queue runs dry and the X/Y servos can slip. One stall of 0.72 s mid-print
slipped X by 15 and Y by 10 step cycles. With QIDI's Klipper on the same
machine, no stall ever emptied the queue.

**The fix.** This module widens the window to **1.25-1.50 s** at startup. It
doesn't edit any Valve Oil file. Valve Oil refuses to start its own Klipper if
any of its files change, so it sets the two values in memory instead. Steps
are still only generated for moves already planned, so pressure-advance
changes still land on the right moves. On QIDI's Klipper it does nothing.

**Valve Oil now does this itself.** From 26.11.30.1 it sets the window to
1.95-2.20 s, deeper than this module's. The module only ever *raises* the
window, so on current Valve Oil it reports the window and leaves it alone; it
stays for anyone on an older Valve Oil.

`QIDI_STEP_QUEUE` reports the window in effect. `low:` and `high:` under
`[qidi_step_queue]` change it.
