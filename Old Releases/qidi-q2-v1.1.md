# QIDI Q2 v1.1

Tag: `qidi-q2-v1.1` - published 2026-09-22T03:22:11Z

New: QIDI_AUTO_CALIBRATE_BED - the same calibration, run over bed centre with the bed lowered clear of the nozzle, for filament that will not clear the purge chute reliably. Ported from QIDI/Max4's same-day addition, using this Q2's own measured values (201 counts/gf, park_x 85, wipe offsets 10/30) rather than the X-Max 4's.

- QIDI_AUTO_CALIBRATE_BED - the whole chain
- QIDI_BED_PREPARE - home, capture the bed-centre position, move to the chute, lower the bed (standalone, motion only)
- QIDI_FLOW_BED_SEARCH, QIDI_FLOW_BED_WIPE, QIDI_PA_BED_MEASURE

Bed drop: 200 mm at 1200 mm/min against a real 265 mm max travel (this Q2's own printer.cfg). Nothing about the existing chute routine (QIDI_AUTO_CALIBRATE, QIDI_CALIBRATE) was changed - the bed routine lives in separate files. Full detail, including one deliberate deviation from a literal port, in CHANGELOG/2026-09-22-bed-routine.md.

Also: the installer .exe is no longer committed to the repo - back to being a Release asset only.

Not yet run on a real Q2 - QIDI_BED_PREPARE (motion only, no heat) should be the first thing proven, watched.

Install: download QIDI-Q2-Calibration-Installer.exe below, or run install.sh. Already on this machine? Run QIDI_UPDATE from the printer's console.
