# QIDI Max4 v1.3.0

Tag: `qidi-max4-v1.3.0` - published 2026-12-02T05:27:31Z

**Valve Oil support, soft X/Y homing, and slip recovery that re-homes.**

Windows: download `QIDI-Max4-Calibration-Installer.exe` below and run it. Already installed: `QIDI_UPDATE`, then restart Klipper from the machine menu. **On Valve Oil, run the installer again instead.** `QIDI_UPDATE` updates only the Klipper that is running, and Valve Oil keeps two.

### Valve Oil support
- **The calibration routines find the purge-chute macro under either name** (`OPTIMIZED_MOVE_TO_TRASH` or `VO_MOVE_TO_TRASH`), and check before anything heats. Valve Oil's Klipper silently ignores unknown commands, so a renamed macro would otherwise have left the nozzle extruding wherever it stood.
- **The installer puts the modules into both Klipper trees** (`~/klipper` and `~/vo-klipper`). Whichever one starts, it finds them.
- **`install.sh` retries the firmware restart once**, for Valve Oil's slower start.

### Soft X/Y homing (new, Valve Oil only, on by default)
After Valve Oil's own find, every `G28` X/Y taps each axis three more times at 2 mm/s. Contact is sensed from the servo drivers' position error, since their stall signal is blind at that speed. Y is re-tapped after X.

| | one home, 1 sigma |
|---|---|
| Valve Oil's own homing | ~150 µm |
| with the taps | 4–22 µm (X), 8–15 µm (Y) |

It adds about 30–40 s per home. Without Valve Oil it hooks nothing.

### Slip recovery that re-homes
With Valve Oil's step-loss monitor and recovery on, a mid-print slip now:
1. lifts
2. re-homes X/Y with the taps
3. reheats
4. primes and wipes
5. resumes

It replaces the in-place correction and allows up to 3 recoveries per print. Because the recovery homes the same way the print started, the recovered origin matches the original.

**The first time, watch it with the bed clear:** `G28`, then `QIDI_HOME_TEST MODE=TAPS COUNT=5`. The thresholds were measured on one Max 4. `QIDI_HOME_ENABLE VALUE=0` turns the taps off. The origin moves once (by up to ~1.5 mm on X), so check that the chute and wiper still line up. Details are in the README's homing section and `HOMING_DESIGN.md`.

Full changelog: `QIDI/Max4/CHANGELOG/2026-12-02-valve-oil-homing.md`

