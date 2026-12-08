# Changelog

One file per addition, named `YYYY-MM-DD-short-name.md`. Not a single growing
log — each entry stands alone so it can be linked to directly (e.g. from a
commit, a release, or when porting the same change to another model).

An entry should say: what was added, which files are new or changed, why it
needed to be a separate routine (if it did) rather than a change to an
existing one, and anything a later port to another model needs to know.

## Entries

- [2026-09-22 — the bed routine](2026-09-22-bed-routine.md) — `QIDI_AUTO_CALIBRATE_BED`,
  for filament that will not clear the purge chute reliably. New files only;
  nothing existing was changed.
- [2026-09-23 — the bed wizard](2026-09-23-bed-wizard.md) — `QIDI_CALIBRATE_BED`,
  the six-question dialog front door for the bed routine, matching
  `QIDI_CALIBRATE`. One new file; nothing existing was changed.
- [2026-09-23 — QIDI_UPDATE adds missing printer.cfg sections](2026-09-23-update-missing-sections.md) —
  a brand-new module's `.py` file installed but its `[section]` was never
  added, so Klipper never loaded it. Fixed in `qidi_update.py`; needs
  `QIDI_UPDATE` run twice to take effect on a printer that already hit it.
- [2026-09-23 — QIDI_UPDATE halted a real printer; fixed](2026-09-23-update-halted-printer.md) —
  the fix above added a section for `qidi_installer.py` too (not a Klipper
  extra), and Klipper refused to start. Fixed by only adding a section for
  files that actually define `load_config`.
- [2026-12-02 — Valve Oil support, soft X/Y homing, re-home slip recovery](2026-12-02-valve-oil-homing.md) —
  chute macro resolved by role before heating; modules installed into both
  Klipper trees; `qidi_home.py` taps X/Y at 2 mm/s on every `G28` and
  replaces Valve Oil's in-place slip correction with a re-home. Valve Oil only.
- [2026-12-02 — deeper step queue, calibration up to 370 °C](2026-12-02-step-queue-370c.md) —
  `qidi_step_queue.py` widens Klipper 0.14's step-generation window from
  0.45-0.70 s to 1.25-1.5 s, so a host stall doesn't empty the queue and slip
  the servos. Every calibration TEMP limit is now 370 °C.
- [2026-12-08 — bed by default, per-run load-cell scale, one installer per firmware](2026-12-08-v1.4.0.md) —
  `QIDI_CALIBRATE` asks where (bed recommended) and both wizards ask for the
  load-cell scale before START; `COUNTS_PER_GF=` per run; stock firmware's
  `MOVE_TO_TRASH`; `qidi_step_queue` only raises; QIDI-firmware and Valve Oil
  installer builds.
- [2026-12-08 — v1.4.1: the wizard's reasons](2026-12-08-v1.4.1.md) —
  the where screen gives the chute-blob reason for the middle of the bed;
  both scale screens call a custom counts/gf a last resort. Wording only.
