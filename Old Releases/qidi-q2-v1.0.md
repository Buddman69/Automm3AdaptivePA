# QIDI Q2 v1.0

Tag: `qidi-q2-v1.0` - published 2026-09-21T08:54:02Z

First tagged release for the Q2, under the per-model repo layout (QIDI/Q2/).

- counts_per_gf measured on a real Q2: 201 (was previously unmeasured, with
  the X-Max 4's 182.96 quoted as a placeholder default).
- qidi_calibration_q2.cfg added, carrying the real park position, wipe
  offsets and 0.4mm nozzle geometry for this machine.
- Same cooldown-ordering and abort-scaling fixes as QIDI Max4 v1.1: the
  calibration chain no longer cools the nozzle between the flow search and
  the PA measurement, and the PA-stage force abort now scales with your
  configured counts_per_gf.
- QIDI-Q2-Calibration-Installer.exe: Windows installer, no Python/SSH/
  terminal needed. Same file is also tracked directly in QIDI/Q2/ in the
  repo.

Not yet verified end-to-end on a real Q2 printer - the numbers above come
from real Q2 load-cell measurements and QIDI's own firmware, but the full
chain (flow search through to a pasted Orca table) has only run on an
X-Max 4 so far. First run should be watched.
