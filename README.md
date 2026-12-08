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

Measures **max volumetric flow** and an **adaptive pressure-advance table**
using a QIDI printer's own toolhead load cell — the one QIDI ships for bed
probing and nothing else. A few minutes, a few grams of filament, and it
prints values ready to paste into OrcaSlicer. No test prints, no eyeballing a
PA tower.

## Pick your printer

Each model is its own complete, self-contained codebase — nothing is shared
between them, deliberately, so a change made for one can never silently affect
another:

| Model | Build | Release | Status |
|---|---|---|---|
| **[QIDI/Max4](QIDI/Max4/)** | QIDI firmware `01.01.07.02` | `qidi-max4-v1.4.1-qidi-fw` | Built and verified on an X-Max 4. |
| | Valve Oil `26.12.03.2` | `qidi-max4-v1.4.1-valve-oil` | Built and verified on an X-Max 4. |
| **[QIDI/Q2](QIDI/Q2/)** | QIDI firmware `01.01.03.04` | `qidi-q2-v1.4.1-qidi-fw` | Pre-release. **Untested by me** — I have no Q2. |
| | QIDI firmware `1.1.1` | `qidi-q2-v1.0.1-qidi-fw-1.1.1` | Pre-release. **Untested by me.** |
| **[QIDI/Plus5](QIDI/Plus5/)** | QIDI firmware `01.01.02.02` | `qidi-plus5-v1.4.1-qidi-fw` | Pre-release. **Completely untested** — I do not own a Plus 5; ported from its firmware data. |
| | Valve Oil `26.12.03.2` | `qidi-plus5-v1.4.1-valve-oil` | Pre-release. **Completely untested.** |

Each release carries its own installer, built for that firmware. Within one
model the calibration code is the same in every build; the build decides the
installer's login defaults, which optional modules it installs, and what it
checks before touching the printer.

Open the model's own `README.md` for install instructions — everything from
here down (updates, licence, support links) is common ground, not shared code.

**On every printer:**

- **Run it in the middle of the bed.** That is the default and the recommended
  way. Over the purge chute the measurement cannot be done properly: it leaves
  a slight blob on the end of the nozzle, which puts an error into the force
  reading, and the extrusion amounts cannot be reduced to stop it because the
  measurement needs them.
- **Leave the load-cell scale (counts per gf) at the stock value.** The wizard
  asks for it; press *Use this*. Measuring your own is a last resort, for when
  results are still implausible after everything else checks out.
- **On Valve Oil 26.12.06 and later**, run the wizard from Fluidd at
  `http://<printer-ip>/fluidd/`. The printer's address now opens Valve Oil UI,
  which cannot show the wizard's dialogs.

## Releases

Every build, for every model, is published on the
[Releases page](https://github.com/Buddman69/Automm3AdaptivePA/releases) —
installers, release notes, and version history all in one place.

From 1.4.0 each release is titled for the firmware it is built for, then our
version - e.g. **Max 4 Valve Oil 26.12.03.2 v1.4.1**. Releases from before
1.4.0 stay on that page for anyone on older firmware; their notes are also
collected in [Old Releases](Old%20Releases/).

## Updating

Once installed, `QIDI_UPDATE` in the printer's own web console fetches new
releases from here directly — no terminal, no re-running the installer. It
asks brand → model → release → confirm as a dialog, the same way the
calibration wizard does, and it only ever installs files that live under
`QIDI/<Model>/` for the model you picked, so one model's release can never
land on the other's printer. See `qidi_update.py` in either model folder for
exactly how.

Releases are tagged `qidi-<model>-vX.Y.Z-<build>` (e.g.
`qidi-max4-v1.4.1-valve-oil`) — one GitHub Release per tag is what makes it
show up in the picker. Two builds of one version contain the same code, so
`QIDI_UPDATE` can install either; pick the one matching your firmware.

**After any update, restart Klipper from the machine/power menu ("Restart
Klipper"), not just `FIRMWARE_RESTART` from the console.** Klipper never
actually exits and restarts its own process on `RESTART` or
`FIRMWARE_RESTART` — both just reinitialize objects inside the same running
Python process, which keeps every already-loaded module's code exactly as it
was. A module that has never been loaded before (a command this update adds
for the first time) still picks up correctly either way. But a module that
was already running - which, after your first install, is every existing
file, including `qidi_update.py` itself - keeps running its OLD code no
matter how many times you `FIRMWARE_RESTART`, because the file on disk
changed but Python's copy in memory did not. Only a real "Restart Klipper"
(from Fluidd's machine panel, or Moonraker's own service restart) actually
respawns the process and picks the new code up.

**The very first time you ever run `QIDI_UPDATE` on a printer installed
before this note was added, run it twice**, with a real Klipper restart
(not just `FIRMWARE_RESTART`) in between. The first run installs whatever
release you pick using the update script already on the printer; if that
script is an old one, it may not do everything a newer one does — and per the
note above, it will keep being the old script until Klipper actually
restarts, not merely reinitializes. Once it has, running `QIDI_UPDATE` a
second time installs the same release again, this time using the script that
first run just put in place, which is what actually ensures every file the
release ships is fully applied. A fresh install already gets the current
script from the start, so this is a one-time step, not an every-update habit.

## Licence

[PolyForm Strict 1.0.0](LICENSE.md). Free for personal and noncommercial use.
Commercial use requires a paid licence — contact the author. Each model folder
carries its own copy of this file, since each is meant to work standalone if
extracted on its own; this one is the canonical copy GitHub shows in the
repo sidebar.

## Troubleshooting

**A new command doesn't show up after `QIDI_UPDATE` says it installed**
(Max4 v1.2.3 onwards) — power cycle the printer, the actual switch off and
on. `FIRMWARE_RESTART` and Fluidd's "Restart Klipper" button both just
reinitialize objects inside the same already-running Python process; they do
not reload code that was already in memory, which after your first install
is everything, including `QIDI_UPDATE` itself — see the note on this under
Updating above. A power cycle is the one thing guaranteed to actually
respawn it. Then run `QIDI_UPDATE` again, and restart Klipper once more
afterwards to load whatever the now-correctly-running update just added.

**`update: download is larger than 25 MB - refusing`** — a release's
zipball is too large. This is a repo-side problem, not something you did;
let me know. In the meantime, install with the standalone installer
instead — it never downloads a release zipball, so it never hits this
limit: run the model's `.exe` from the [Releases
page](https://github.com/Buddman69/Automm3AdaptivePA/releases) (Windows), or
`./install.sh <printer-ip>` (macOS/Linux). See the model's own README's
Install section for detail.

**Your printer's model doesn't appear in the `QIDI_UPDATE` picker** — no
release has been tagged for it yet. Message me on Discord (`buddman69`) and
I'll look at adding it.

**An update went wrong** — `QIDI_UPDATE ROLLBACK=1` restores the files from
before the last install.
