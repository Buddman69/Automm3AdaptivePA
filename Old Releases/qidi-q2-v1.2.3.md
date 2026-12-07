# QIDI Q2 v1.2.3

Tag: `qidi-q2-v1.2.3` - published 2026-09-23T05:22:06Z

From here on, Q2 version numbers track Max4's in parallel — a given vX.Y.Z
on one side means "as of the same day's changes" on the other, not that
every Max4 change necessarily applies to the Q2 (it's a different machine,
ported deliberately, never mirrored blindly). This release jumps 1.1 → 1.2.3
to line up with Max4's own v1.2.3, skipping the intermediate numbers that
were Max4-only fixes for a bug this Q2 never shipped.

**New: QIDI_CALIBRATE_BED** — the same six-question Fluidd dialog
`QIDI_CALIBRATE` already had, now in front of the bed routine too. Same
buttons, same "nothing runs until START" guarantee, same 0.4mm nozzle
default. See CHANGELOG/2026-09-23-bed-wizard.md.

**Fixed: QIDI_UPDATE now adds `printer.cfg` sections for brand-new
modules.** Previously it copied a new module's files but never gave it a
config section, so the module's command never registered even though the
update reported success. This Q2 goes straight to the fixed version — the
broken intermediate state this bug came from on the Max4 side was never
released here. See CHANGELOG/2026-09-23-update-sections.md.

**If you've used QIDI_UPDATE on this Q2 before today**, updating to this
release needs one extra round trip the first time:

1. Run `QIDI_UPDATE` — installs this release using whatever `qidi_update.py`
   is already on your printer.
2. **Power cycle the printer** — the actual switch, off and on. Not
   `FIRMWARE_RESTART`, not Fluidd's "Restart Klipper" button — neither
   actually respawns the klippy process, so neither picks up the fixed
   `qidi_update.py` that step 1 just installed.
3. Run `QIDI_UPDATE` again — now the fixed script runs and back-fills
   `QIDI_CALIBRATE_BED`'s section.

Full detail in the README's new "Updating" section.

**README additions, closing out GitHub issue #1:**
- A firmware-requirement warning: this project targets `01.01.02.04` and
  newer only. Older firmware (reported: `1.1.1`) exposes the load cell's
  read call differently, which surfaces as
  `flow_ramp: read_origin_data is not callable` — the calibration refusing
  to guess at an unfamiliar driver, not a crash.
- A "Troubleshooting" section, including a typed-parameter workaround for
  Fluidd's buttons-only dialogs (there's no text-input verb available to a
  Klipper macro): `QIDI_CALIBRATE TEMP=275 NOZZLE=0.4 LAYER=0.20 WIDTH=0.42
  BLOCKS=12 POINTS=5` jumps straight to the review screen with nothing left
  to click but START.
