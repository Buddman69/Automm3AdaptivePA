# QIDI Max4 v1.2

Tag: `qidi-max4-v1.2` - published 2026-09-22T02:34:03Z

New: QIDI_AUTO_CALIBRATE_BED - the same calibration, run over bed centre with the bed lowered clear of the nozzle, for filament that will not clear the purge chute reliably.

- QIDI_AUTO_CALIBRATE_BED - the whole chain
- QIDI_BED_PREPARE - home, capture the bed-centre position, move to the chute, lower the bed (standalone, motion only)
- QIDI_FLOW_BED_SEARCH, QIDI_FLOW_BED_WIPE, QIDI_PA_BED_MEASURE

Nothing about the existing chute routine (QIDI_AUTO_CALIBRATE, QIDI_CALIBRATE) was changed - the bed routine lives in separate files. Full detail in CHANGELOG/2026-09-22-bed-routine.md.

Also: the installer .exe is no longer committed to the repo - back to being a Release asset only.

Install: download QIDI-Max4-Calibration-Installer.exe below, or run install.sh. Already on this machine? Run QIDI_UPDATE from the printer's console.
