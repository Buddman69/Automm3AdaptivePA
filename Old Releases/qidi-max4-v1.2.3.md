# QIDI Max4 v1.2.3

Tag: `qidi-max4-v1.2.3` - published 2026-09-23T03:44:42Z

Fixes a real regression from v1.2.2: `_ensure_sections()` added a `printer.cfg` section for EVERY `qidi_*.py` file in a release, including `qidi_installer.py` (the Windows PC-side installer, not a Klipper extra). It has no `load_config`, so Klipper halted with "Section 'qidi_installer' is not a valid config section."

Now only files that actually define `load_config` get a section - checked by inspecting the real imported module, not by name-matching. See QIDI/Max4/CHANGELOG/2026-09-23-update-halted-printer.md.

**If your printer is already halted on this error**, QIDI_UPDATE can't run (Klipper won't start at all) - remove the `[qidi_installer]` section from `printer.cfg` by hand first, then update as normal.

**Remember: since v1.2.2, QIDI_UPDATE's own code changes need Klipper to actually restart to take effect - and the reliable way to do that is a power cycle** (the actual switch, off and on). `FIRMWARE_RESTART` and Fluidd's "Restart Klipper" button both just reinitialize objects inside the same already-running Python process - on at least one printer, three separate uses of that button never actually respawned the process. Power cycle, then run QIDI_UPDATE again, then restart Klipper once more afterwards. See the root README's Updating and Troubleshooting sections.
