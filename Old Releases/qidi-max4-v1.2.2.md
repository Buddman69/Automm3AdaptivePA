# QIDI Max4 v1.2.2

Tag: `qidi-max4-v1.2.2` - published 2026-09-23T03:13:28Z

Fixes `QIDI_UPDATE`: it copied a release's files but never added a brand-new module's section to `printer.cfg`, so Klipper never loaded it - `QIDI_CALIBRATE_BED` (v1.2.1) installed but did not run. `_ensure_sections()` now adds any missing section automatically, backing up `printer.cfg` first. See QIDI/Max4/CHANGELOG/2026-09-23-update-missing-sections.md.

**Needs QIDI_UPDATE run TWICE to take effect**, since the first run still executes the old buggy code to install this very fix:
1. Run QIDI_UPDATE, install v1.2.2, FIRMWARE_RESTART.
2. Run QIDI_UPDATE again, install v1.2.2 (or later) a second time - this run uses the fixed code and adds the missing [qidi_cal_wizard_bed] section. FIRMWARE_RESTART again.
3. QIDI_CALIBRATE_BED should now exist.
