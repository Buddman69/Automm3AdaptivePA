# QIDI Max4 v1.1

Tag: `qidi-max4-v1.1` - published 2026-09-21T08:04:53Z

First tagged release under the new per-model repo layout (QIDI/Max4/).

- Fixed: the calibration chain no longer cools the nozzle between the flow search and the PA measurement (was causing false force aborts on the PA stage).
- Fixed: the PA-stage force abort now scales with your configured counts_per_gf, instead of a hardcoded value.
- Wipe: both stages now do 6 long strokes then 4 shorter ones, matching each other and clearing the chute more reliably.
- New: QIDI_UPDATE - install future updates from the printer's own console, no terminal needed. See QIDI/Max4/README.md.

Install: download QIDI-Calibration-Installer.exe below, or run install.sh.
