# qidi_cal_wizard_bed.py - run the BED calibration from the Fluidd console,
# with the same asked-not-typed dialog QIDI_CALIBRATE gives the chute routine
#
# Copyright (C) 2026  Budd
#
# WHY THIS EXISTS, SEPARATELY FROM qidi_cal_wizard.py
#   QIDI_AUTO_CALIBRATE_BED (qidi_auto_cal_bed.py) only ever ran off command-
#   line parameters and their defaults - no dialog, unlike the chute routine's
#   QIDI_CALIBRATE. QIDI_CALIBRATE_BED is that missing front door: it asks the
#   same six questions, as the same kind of dialog, then runs
#   QIDI_AUTO_CALIBRATE_BED with the answers instead of QIDI_AUTO_CALIBRATE.
#
#   A full duplicate of qidi_cal_wizard.py, not an import of it or a shared
#   base class - consistent with every other bed-routine file in this project
#   (qidi_flow_bed_search.py, qidi_pa_bed_measure.py, qidi_auto_cal_bed.py),
#   so nothing added here can ever change what QIDI_CALIBRATE does. See
#   CHANGELOG/.
#
#   Registers its OWN command names throughout (QIDI_CALIBRATE_BED,
#   _QIDI_CAL_BED_STEP) rather than reusing the chute wizard's - both modules
#   are meant to be loaded at once, and Klipper's gcode dispatcher raises if
#   two extras register the same command name.
#
# HOW THE DIALOG WORKS, AND WHAT IT CANNOT DO
#   See qidi_cal_wizard.py's header - identical mechanism, identical Fluidd
#   verb set (begin/text/button/footer_button/show/end, no text input, one
#   body button per row, no cancel callback so every screen carries its own).
#
# USAGE
#   [qidi_cal_wizard_bed]
#
#   QIDI_CALIBRATE_BED                        ask everything
#   QIDI_CALIBRATE_BED DRY=1                  same, but START does a dry run
#   QIDI_CALIBRATE_BED LAYER=0.18 WIDTH=0.65  pre-seed, skip the geometry
#                                              screens
#   QIDI_CALIBRATE_BED TEMP=265 BLOCKS=20     pre-seed anything else
#   QIDI_CALIBRATE_BED COUNTS_PER_GF=190.5    your own load-cell scale
#
#   Pre-seeded values skip their screen, exactly as QIDI_CALIBRATE does.
#
# THE LOAD-CELL SCALE SCREEN
#   Last question before the review. It starts at the stock scale this build
#   ships with (stock_counts_per_gf: in this section to change it) and can be
#   stepped to someone's own measured value; printer.cfg's counts_per_gf is one
#   button away when it differs. The answer goes to the chain as COUNTS_PER_GF=
#   and holds for that one run only.

import logging

# Identical to qidi_cal_wizard.py - duplicated on purpose, not shared, same as
# every other pair of chute/bed files in this project.
NOZZLE_GEOM = {
    0.2: (0.10, 0.22),
    0.4: (0.20, 0.42),
    0.6: (0.24, 0.62),
    0.8: (0.40, 0.82),
}

TEMP_STEPS = (20, 5, 1)
DEFAULT_TEMP = 275.0

# QIDI_AUTO_CALIBRATE_BED takes TEMP above=150 (exclusive) up to 370
# (inclusive), the same bounds as the chute chain. Clamp inside those.
TEMP_MIN = 155.0
TEMP_MAX = 370.0

BLOCKS_CHOICES = [(12, "standard - about 4 min"),
                  (20, "better - about 6 min"),
                  (30, "best - about 9 min")]

POINTS_CHOICES = [(3, "quick - a coarse curve"),
                  (5, "standard"),
                  (7, "detailed - more table rows")]

GEOM_STEPS = (0.04, 0.01)

# The load-cell scale this build ships with: measured on one Q2 over 15 points,
# 8.5-2063 gf. 201, not the 205 a full-range fit gives, so the force abort
# fires early rather than late - see qidi_flow_ramp.py.
# The same bounds the stages accept.
STOCK_COUNTS_PER_GF = 201.0
SCALE_STEPS = (10., 1., 0.1)
SCALE_MIN = 50.
SCALE_MAX = 1000.

SCREENS = ('temp', 'nozzle', 'geom', 'blocks', 'points', 'scale', 'review')

ANSWERS = {'temp': ('temp',), 'nozzle': ('nozzle',),
           'geom': ('layer', 'width'), 'blocks': ('blocks',),
           'points': ('points',), 'scale': ('scale',)}

KEY_SCREEN = {'temp': 'temp', 'nozzle': 'nozzle', 'blocks': 'blocks',
              'points': 'points', 'scale': 'scale'}


class QidiCalWizardBed:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.def_nozzle = config.getfloat('nozzle_diameter', 0.4, above=0.)
        self.def_temp = config.getfloat('default_temp', DEFAULT_TEMP,
                                        minval=TEMP_MIN, maxval=TEMP_MAX)
        self.stock_scale = config.getfloat('stock_counts_per_gf',
                                           STOCK_COUNTS_PER_GF,
                                           minval=SCALE_MIN, maxval=SCALE_MAX)
        self.state = {}
        self.seeded = set()
        self.visited = set()
        self.dry = False
        self.gcode.register_command('QIDI_CALIBRATE_BED', self.cmd_CALIBRATE,
                                    desc=self.cmd_CALIBRATE_help)
        self.gcode.register_command('_QIDI_CAL_BED_STEP', self.cmd_STEP,
                                    desc=self.cmd_STEP_help)

    # -- dialog plumbing ---------------------------------------------------
    def _raw(self, line):
        self.gcode.respond_raw("// action:" + line)

    def _close(self):
        self._raw("prompt_end")

    def _paint(self, title, lines, buttons, footer):
        """buttons and footer are (label, gcode, colour) triples."""
        self._close()                       # clear any stale dialog first
        self._raw("prompt_begin " + title)
        for t in lines:
            self._raw("prompt_text " + (t if t else " "))
        for label, cmd, colour in buttons:
            self._raw("prompt_button %s|%s|%s" % (label, cmd, colour))
        for label, cmd, colour in footer:
            self._raw("prompt_footer_button %s|%s|%s" % (label, cmd, colour))
        self._raw("prompt_show")

    def _target_temp(self):
        ext = self.printer.lookup_object('extruder', None)
        if ext is None:
            return 0.0
        try:
            return float(ext.get_status(self.reactor.monotonic())['target'])
        except Exception:
            return 0.0

    def _config_scale(self):
        """printer.cfg's counts_per_gf for the bed force stages, or None if
        it is not set or reads the same as the stock value."""
        for name in ('qidi_flow_bed_search', 'qidi_pa_bed_measure'):
            obj = self.printer.lookup_object(name, None)
            v = getattr(obj, 'counts_per_gf', None) if obj else None
            if isinstance(v, (int, float)) and abs(v - self.stock_scale) > 0.005:
                return float(v)
        return None

    # -- the screens -------------------------------------------------------
    def _screen_temp(self):
        big, mid, small = TEMP_STEPS
        b = []
        for step in (-big, -mid, -small, small, mid, big):
            b.append(("temp   %+d C" % step,
                      "_QIDI_CAL_BED_STEP ADJ=temp BY=%d" % step,
                      "orange" if abs(step) == big else "amber"))
        started = self._target_temp()
        lines = ["%.0f C" % self.state.get('temp', DEFAULT_TEMP),
                 "Nozzle temperature to calibrate at.",
                 "Use the value you actually print this filament at."]
        if started >= 150.:
            lines.append("(started from the target already set: %.0f C)"
                         % started)
        return ("Calibrate Bed 1/7  -  Temperature", lines, b,
                [("Use this", "_QIDI_CAL_BED_STEP DONE=temp", "primary"),
                 self._cancel()])

    def _screen_nozzle(self):
        b = []
        for d in sorted(NOZZLE_GEOM):
            colour = "primary" if abs(d - self.def_nozzle) < 1e-6 else "secondary"
            h, w = NOZZLE_GEOM[d]
            b.append(("%.1f mm      (%.2f layer / %.2f width)" % (d, h, w),
                      "_QIDI_CAL_BED_STEP SET=nozzle VAL=%.1f" % d, colour))
        return ("Calibrate Bed 2/7  -  Nozzle",
                ["Which nozzle is fitted.",
                 "This only picks the starting geometry - you can adjust it "
                 "next."],
                b, [self._back('temp'), self._cancel()])

    def _screen_geom(self):
        h = self.state.get('layer')
        w = self.state.get('width')
        coarse, fine = GEOM_STEPS
        b = []
        for key, colour in (('layer', 'blue'), ('width', 'teal')):
            for step in (-coarse, -fine, fine, coarse):
                b.append(("%s   %+.2f" % (key, step),
                          "_QIDI_CAL_BED_STEP ADJ=%s BY=%.2f" % (key, step),
                          colour))
        return ("Calibrate Bed 3/7  -  Geometry",
                ["%.2f mm layer  /  %.2f mm line width" % (h, w),
                 "The table is only valid for the geometry it is measured at.",
                 "To jump straight to a value instead, cancel and run:",
                 "QIDI_CALIBRATE_BED LAYER=0.18 WIDTH=0.65"],
                b,
                [("Use these", "_QIDI_CAL_BED_STEP DONE=geom", "primary"),
                 self._back('nozzle'), self._cancel()])

    def _screen_blocks(self):
        b = [("%d blocks   %s" % (n, what),
              "_QIDI_CAL_BED_STEP SET=blocks VAL=%d" % n,
              "primary" if n == 12 else "secondary")
             for n, what in BLOCKS_CHOICES]
        return ("Calibrate Bed 4/7  -  Precision",
                ["How many square-wave blocks per flow point.",
                 "Precision comes from transition count and averages down "
                 "cleanly, so more blocks keeps helping."],
                b, [self._back('geom'), self._cancel()])

    def _screen_points(self):
        b = [("%d points   %s" % (n, what),
              "_QIDI_CAL_BED_STEP SET=points VAL=%d" % n,
              "primary" if n == 5 else "secondary")
             for n, what in POINTS_CHOICES]
        return ("Calibrate Bed 5/7  -  Flow points",
                ["How many flow rates to measure PA at.",
                 "Each one becomes two rows of the Orca table."],
                b, [self._back('blocks'), self._cancel()])

    def _screen_scale(self):
        """Steppers again - there is no text input. Starts at the stock value
        this build ships with; printer.cfg's own value is one button away."""
        b = []
        for step in sorted(SCALE_STEPS, reverse=True):
            for sign in (-1, 1):
                b.append(("scale   %+g" % (sign * step),
                          "_QIDI_CAL_BED_STEP ADJ=scale BY=%g" % (sign * step),
                          "orange" if step == SCALE_STEPS[0] else "amber"))
        b.append(("Stock value   %.2f" % self.stock_scale,
                  "_QIDI_CAL_BED_STEP SET=scale VAL=%.2f" % self.stock_scale,
                  "secondary"))
        cfg = self._config_scale()
        if cfg is not None:
            b.append(("printer.cfg value   %.2f" % cfg,
                      "_QIDI_CAL_BED_STEP SET=scale VAL=%.2f" % cfg,
                      "secondary"))
        return ("Calibrate Bed 6/7  -  Load-cell scale",
                ["%.2f counts per gram-force" % self.state['scale'],
                 "Leave this at the stock value and press Use this.",
                 "Entering your own is a last resort: only if results are "
                 "still implausible after everything else checks out.",
                 "Every force and the 1650 gf safety abort use this number."],
                b,
                [("Use this", "_QIDI_CAL_BED_STEP DONE=scale", "primary"),
                 self._back('points'), self._cancel()])

    def _screen_review(self):
        s = self.state
        lines = ["%.0f C     %.1f mm nozzle" % (s['temp'], s['nozzle']),
                 "%.2f layer / %.2f width" % (s['layer'], s['width']),
                 "%d blocks at %d flow points" % (s['blocks'], s['points']),
                 "%.2f counts/gf%s" % (s['scale'],
                                       "  (stock)" if abs(
                                           s['scale'] - self.stock_scale)
                                       < 0.005 else "  (your own)"),
                 ""]
        if self.dry:
            lines += ["DRY RUN - prints the plan only.",
                      "Nothing heats, nothing moves.", "",
                      self._command_line() + " DRY=1"]
            buttons = [("START DRY RUN - plan only",
                        "_QIDI_CAL_BED_STEP GO=1 DRY=1", "primary"),
                       ("No - run it for real (heats and extrudes)",
                        "_QIDI_CAL_BED_STEP GO=1", "error")]
        else:
            lines += ["This HEATS and EXTRUDES over the BED CENTRE, bed "
                      "lowered clear of the nozzle - not the purge chute.",
                      "Stay with the machine.", "",
                      self._command_line()]
            buttons = [("START", "_QIDI_CAL_BED_STEP GO=1", "primary"),
                       ("Dry run - plan only, no heat, no motion",
                        "_QIDI_CAL_BED_STEP GO=1 DRY=1", "secondary")]
        return ("Calibrate Bed 7/7  -  %s" % ("Dry run" if self.dry
                                              else "Ready"),
                lines, buttons, [self._back('scale'), self._cancel()])

    def _back(self, screen):
        return ("Back", "_QIDI_CAL_BED_STEP GOTO=%s" % screen, "secondary")

    def _cancel(self):
        return ("Cancel", "_QIDI_CAL_BED_STEP CANCEL=1", "error")

    def _command_line(self):
        s = self.state
        return ("QIDI_AUTO_CALIBRATE_BED TEMP=%.0f BLOCKS=%d POINTS=%d "
                "LAYER=%.3f WIDTH=%.3f COUNTS_PER_GF=%.2f"
                % (s['temp'], s['blocks'], s['points'], s['layer'], s['width'],
                   s['scale']))

    # -- the state machine -------------------------------------------------
    def _show(self, name):
        title, lines, buttons, footer = getattr(self, '_screen_' + name)()
        self.visited.add(name)
        self._paint(title, lines, buttons, footer)

    def _advance(self, frm=None):
        start = 0 if frm is None else SCREENS.index(frm) + 1
        for name in SCREENS[start:-1]:
            if not all(k in self.seeded for k in ANSWERS[name]):
                return name
        return 'review'

    def _unready(self):
        for name in SCREENS[:-1]:
            answered = all(k in self.seeded for k in ANSWERS[name])
            if not answered and name not in self.visited:
                return name
            if any(self.state.get(k) is None for k in ANSWERS[name]):
                return name
        return None

    def _set_nozzle(self, d, reseed=False):
        self.state['nozzle'] = d
        h, w = NOZZLE_GEOM.get(round(d, 2),
                               (round(d / 2., 2), round(d + .02, 2)))
        for key, val in (('layer', h), ('width', w)):
            if key in self.seeded:
                continue        # typed on the command line - never clobber it
            if reseed or self.state.get(key) is None:
                self.state[key] = val

    def _adjust(self, key, by):
        noz = self.state.get('nozzle', self.def_nozzle)
        v = round(self.state.get(key, 0.) + by, 3)
        if key == 'temp':
            self.state[key] = min(max(v, TEMP_MIN), TEMP_MAX)
            return
        if key == 'scale':
            self.state[key] = min(max(round(self.state[key] + by, 2),
                                      SCALE_MIN), SCALE_MAX)
            return
        if key == 'layer':
            v = min(max(v, 0.04), round(0.75 * noz, 3))
        else:
            v = min(max(v, round(0.8 * noz, 3)), round(2.0 * noz, 3))
        self.state[key] = v

    # -- commands ----------------------------------------------------------
    cmd_CALIBRATE_help = ("Ask for the BED calibration settings as dialogs "
                          "in the printer's web UI, then run the whole "
                          "thing over the bed centre instead of the purge "
                          "chute. [DRY=1] [TEMP=] [NOZZLE=] [LAYER=] "
                          "[WIDTH=] [BLOCKS=] [POINTS=] [COUNTS_PER_GF=] "
                          "pre-seed and skip their question.")

    def cmd_CALIBRATE(self, gcmd):
        err_cls = type(gcmd.error("probe"))
        try:
            self.state = {}
            self.seeded = set()
            self.visited = set()
            self.dry = bool(gcmd.get_int('DRY', 0))
            noz = gcmd.get_float('NOZZLE', None, above=0.)
            if noz is not None:
                self.seeded.add('nozzle')
            self._set_nozzle(round(noz if noz is not None
                                   else self.def_nozzle, 2))
            tgt = self._target_temp()
            self.state['temp'] = (tgt if tgt >= 150. else self.def_temp)
            # The stock scale unless the command line gives one.
            self.state['scale'] = self.stock_scale
            cpg = gcmd.get_float('COUNTS_PER_GF', None, minval=SCALE_MIN,
                                 maxval=SCALE_MAX)
            if cpg is not None:
                self.state['scale'] = cpg
                self.seeded.add('scale')
            for key, param in (('temp', 'TEMP'), ('layer', 'LAYER'),
                               ('width', 'WIDTH')):
                v = gcmd.get_float(param, None, above=0.)
                if v is not None:
                    self.state[key] = v
                    self.seeded.add(key)
            for key, param in (('blocks', 'BLOCKS'), ('points', 'POINTS')):
                v = gcmd.get_int(param, None, minval=1)
                if v is not None:
                    self.state[key] = v
                    self.seeded.add(key)
            gcmd.respond_info(
                "wizard: answer the dialog in the printer's web UI (or in "
                "OrcaSlicer's Device tab - same page). Nothing heats or "
                "moves until you press START. This is the BED routine - "
                "bed centre, bed lowered, not the purge chute.")
            self._show(self._advance())
        except err_cls:
            raise
        except Exception as e:
            logging.exception("qidi_cal_wizard_bed: unhandled error")
            raise gcmd.error("wizard: internal error: %s: %s"
                             % (type(e).__name__, str(e)[:160]))

    cmd_STEP_help = "Internal - the bed wizard's dialog buttons call this."

    def cmd_STEP(self, gcmd):
        err_cls = type(gcmd.error("probe"))
        try:
            return self._step(gcmd)
        except err_cls:
            raise
        except Exception as e:
            logging.exception("qidi_cal_wizard_bed: unhandled error")
            self._close()
            raise gcmd.error("wizard: internal error: %s: %s"
                             % (type(e).__name__, str(e)[:160]))

    def _step(self, gcmd):
        if gcmd.get_int('CANCEL', 0):
            self._close()
            gcmd.respond_info("wizard: cancelled - nothing was run.")
            return

        key = gcmd.get('SET', None)
        if key is not None:
            if key not in KEY_SCREEN:
                raise gcmd.error("wizard: cannot set '%s'" % (key,))
            val = gcmd.get_float('VAL', None)
            if val is None:
                raise gcmd.error("wizard: SET=%s needs VAL=" % (key,))
            if key == 'nozzle':
                self._set_nozzle(round(val, 2), reseed=True)
            elif key in ('blocks', 'points'):
                self.state[key] = int(val)
            elif key == 'scale':
                # A preset button on the scale screen: stay there to confirm.
                self.state[key] = min(max(round(val, 2), SCALE_MIN), SCALE_MAX)
                self._show('scale')
                return
            else:
                self.state[key] = val
            self._show(self._advance(KEY_SCREEN[key]))
            return

        adj = gcmd.get('ADJ', None)
        if adj is not None:
            if adj not in ('layer', 'width', 'temp', 'scale'):
                raise gcmd.error("wizard: cannot adjust '%s'" % (adj,))
            self._adjust(adj, gcmd.get_float('BY', 0.))
            self._show(adj if adj in ('temp', 'scale') else 'geom')
            return

        done = gcmd.get('DONE', None)
        if done is not None:
            if done not in SCREENS:
                raise gcmd.error("wizard: no screen '%s'" % (done,))
            self._show(self._advance(done))
            return

        if gcmd.get_int('GO', 0):
            unready = self._unready()
            if unready is not None:
                self._show(unready)     # refuse to launch half-answered
                return
            dry = gcmd.get_int('DRY', 0)
            self._close()
            cmd = self._command_line() + (" DRY=1" if dry else "")
            gcmd.respond_info("wizard: running  %s" % (cmd,))
            self.gcode.run_script_from_command(cmd)
            return

        goto = gcmd.get('GOTO', None)
        self._show(goto if goto in SCREENS else self._advance())


def load_config(config):
    return QidiCalWizardBed(config)
