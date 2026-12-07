# QIDI Max4 v1.3.1

Tag: `qidi-max4-v1.3.1` - published 2026-12-02T05:46:48Z

**A deeper step queue, so a Klipper stall doesn't slip X/Y, and calibration up to 370 °C.**

**To install:**
- **Windows:** download `QIDI-Max4-Calibration-Installer.exe` below and run it.
- **Already installed:** run `QIDI_UPDATE`, then restart Klipper from the machine menu.
- **On Valve Oil, run the installer again instead.** `QIDI_UPDATE` updates only the Klipper that is running, and Valve Oil keeps two.

### Deeper step queue (new, Valve Oil's Klipper)
Valve Oil's Klipper (Klipper 0.14) prepares motor steps only **0.45–0.70 s** ahead of the print. If Klipper's main loop stalls for longer than that, the queue runs dry and the X/Y servos can slip. One 0.72 s stall mid-print slipped X by 15 and Y by 10 step cycles.

`qidi_step_queue` widens that window to **1.25–1.50 s** at startup.
- **It doesn't edit any Valve Oil file.** Valve Oil won't start its own Klipper if one has changed, so the two values are set in memory instead.
- **Pressure-advance changes still land on the right moves.**
- **`QIDI_STEP_QUEUE`** shows the window in effect.
- **On QIDI's Klipper it does nothing.**

### Calibration up to 370 °C
Every calibration command and both wizards now accept nozzle temperatures up to 370 °C; the Max 4's `max_temp` is 375. Before, the flow ramp stopped at 300 °C and the rest at 345 °C.

Full changelog: `QIDI/Max4/CHANGELOG/2026-12-02-step-queue-370c.md`

