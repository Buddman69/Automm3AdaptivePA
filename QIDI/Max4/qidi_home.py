# qidi_home.py - soft X/Y homing taps sensed by the servos' position error,
#                and slip recovery that homes with them
#
# Copyright (C) 2026  Budd
# Licensed under PolyForm Strict 1.0.0 - see LICENSE.md.
#
# WHAT IT DOES
#   Every X/Y home keeps Valve Oil's own find (two fast stall-detected
#   touches), then taps the same end of the axis `taps` more times at 2 mm/s.
#   A tap does not wait for the drivers' stall signal - at 2 mm/s it never
#   fires (2026-12-02: a 5 mm/s tap pushed 2.5 mm into the frame without
#   one). Instead the tap reads both drivers' position error over the servo
#   bus while it moves, stops itself once the push builds, and fits where
#   the push reached a set level: the point of contact. The first tap is
#   checked against Valve Oil's find; the mean contact of the rest becomes
#   position_endstop. Full reasoning in HOMING_DESIGN.md.
#
#   Only on Valve Oil: without its homing (_VO_PREP_XY_HOME) or QIDI's
#   closed-loop X/Y drivers, nothing is hooked and homing is unchanged.
#
#   A step-loss slip during a print then recovers by homing X and Y this same
#   way, in place of Valve Oil's in-place correction: lift, home X/Y, chute,
#   heat, prime, wipe, back to the print.
#
# THE MEASUREMENT
#   One count of driver position error is 0.76 um (51200 per 39 mm turn).
#   The ends of X and Y are not hard stops but springs (2026-12-02 traces):
#   the error starts rising ~1.4 mm before Valve Oil's X home and ~0.3 mm
#   before its Y home, and climbs only ~85-135 counts per mm commanded.
#   A tap starts 4 mm out; its first 0.3-2.0 mm give each driver's steady
#   lag. The push is the two drivers' distances from their lag, added; the
#   tap stops when it reaches stop_counts (90). Each driver gets a straight
#   line over the last `window` (0.5 mm) of reads, and the contact is where
#   the two lines' sum crosses level_counts (60). Reads are timed on the host
#   and placed on the commanded path through Klipper's own step history.
#
#   Measured (QIDI_HOME_TEST MODE=TAPS, 2026-12-02): one home repeats to
#   4-22 um X, 8-15 um Y (1 sigma), against ~150 um for Valve Oil's own.
#
#   The drivers lose a whole cycle (1024 counts, 0.78 mm) past half a cycle
#   of error, and near full torque at a quarter. 90 counts summed is at most
#   about a third of full torque. Each driver's resting error is read before
#   and after every tap; a change of more than half a cycle fails the tap as
#   a slip.
#
# WHY THE PRINT-START HOME MUST MATCH THE RECOVERY HOME
#   A recovery home done differently from the home the print started on would
#   shift every layer after it by the difference. So both go through the same
#   taps: G28 itself is changed.
#
# HOW IT HOOKS IN, without touching Valve Oil's files (GPLv3, never copied)
#   G28 is QIDI's macro; it calls Valve Oil's [homing_override], which homes
#   each axis by calling itself again (renamed G28.6245197 X / Y). This module
#   wraps that renamed handler, found by identity rather than by name, and adds
#   the taps after each inner X or Y home - before Valve Oil backs off and
#   before Z. The taps run under a name Valve Oil's homing guard does not
#   watch, since they are not stall-detected touches; this module stops them
#   itself, and also stops one whose drivers go quiet.
#
#   _VO_STEP_LOSS_RECOVER is the macro Valve Oil's monitor runs on a slip when
#   vo_step_loss_recovery is on. This module replaces that command at startup.
#
# SAFETY
#   A tap travels approach + margin (5 mm) at most, at <= 5 mm/s, and stops
#   at stop_counts of error. Three unanswered reads in a row stop it too.
#   After any tap, failed or not, the axis backs off the frame. A failed tap
#   fails the home - it never carries on with a doubtful position. A failed
#   recovery fails the macro, and Valve Oil's monitor then pauses the print.
#
# USAGE
#   [qidi_home]
#   #enable: True          taps on every G28 X/Y
#   #recovery: True        replace Valve Oil's slip correction
#
#   QIDI_HOME_PROBE AXIS=Y [SPEED=2] [CURRENT=run|homing]
#                                  one tap on a homed axis, trace saved - the
#                                  first thing to run on a new machine
#   QIDI_HOME_TEST [MODE=TAPS|HOME] [COUNT=5]
#                                  repeatability: tap sets with the motors
#                                  kept on (TAPS), or full G28s (HOME)
#   QIDI_HOME_ENABLE [VALUE=0|1]   switch the taps off/on (saved)
#   QIDI_SLIP_RECOVER [TEST=1]     run the slip recovery now (TEST=1: idle)

import logging
import math
import os
import time

ENABLE_VARIABLE = 'qidi_home'
AXES = 'xy'
READ_POSITION_ERROR = 0x39
COUNTS_PER_TURN = 51200
READ_TIMEOUT = 0.06
SILENT_LIMIT = 3
BASELINE_START = 0.3      # mm into the approach before the lag is steady
ARM_BEFORE = 2.0          # mm before position_endstop the stop arms; X's
                          # soft end starts 1.4 mm before Valve Oil's home
MIN_BASELINE = 5          # reads per driver
MIN_FIT = 6               # reads past the fitted contact
SLOPE_RANGE = (0.04, 3.2)  # mm of the two drivers' summed error per mm
                           # commanded near the stop; each driver measured
                           # 0.03-0.14 (2026-12-02)
CYCLE = 1024              # counts in one step cycle
SLIP_COUNTS = 512         # a resting error this far off is a lost cycle
REST_READS = 3            # reads per driver for a resting error
MIN_WINDOW = 4            # reads per driver in the fitted window
FIT_TRIES = 3             # a tap whose climb can't be read is redone
FAIL_TRACES = 20          # failed-tap traces kept
TRACE_DIR = os.path.expanduser('~/printer_data/qidi_pa/home')


def EARLY_LIMIT(stop_counts):
    return min(2 * stop_counts, 320)

RECOVER_MACRO = '_VO_STEP_LOSS_RECOVER'
# Present only when Valve Oil's homing is installed; taps hook nothing without.
VO_HOMING_MACROS = ('_VO_PREP_XY_HOME',)
RECOVER_STATE = 'qidi_slip_recover'
# Valve Oil's chute, wipe and exit macros, current name first.
TRASH_MACROS = ('OPTIMIZED_MOVE_TO_TRASH', 'VO_MOVE_TO_TRASH')
WIPE_DROP_MACROS = ('VO_WIPE_NOZZLE_DROP',)
WIPE_MACROS = ('_VO_WIPE_NOZZLE', '_OPTIMIZED_WIPE_NOZZLE')
DROP_MACROS = ('_VO_CHUTE_DROP', '_OPTIMIZED_CHUTE_DROP')
LEAVE_MACROS = ('_VO_LEAVE_CHUTE',)


def _homing_module():
    # Klipper's own homing (Valve Oil's build of it at runtime); the tests put
    # a fake on sys.path under the same name.
    try:
        from . import homing
    except ImportError:
        import homing
    return homing


def query_frame(addr):
    frame = [0xfa, addr, READ_POSITION_ERROR]
    return bytes(frame + [sum(frame) & 0xff])


def parse_reply(data):
    """(addr, position error) from an FB addr 39 int32 sum8 reply, else None."""
    data = bytes(data)
    if len(data) != 8 or data[0] != 0xfb or data[2] != READ_POSITION_ERROR \
            or sum(data[:-1]) & 0xff != data[-1]:
        return None
    return data[1], int.from_bytes(data[3:7], 'big', signed=True)


def spread(values):
    return max(values) - min(values) if values else 0.


def mean(values):
    return sum(values) / len(values)


def median(values):
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.


def sd(values):
    if len(values) < 2:
        return 0.
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))


def robust_sigma(values):
    m = median(values)
    return 1.4826 * median([abs(v - m) for v in values])


def _hinge_sse(rows, u0):
    """Sum of squares for: error flat at zero up to u0, then a straight rise
    with its own slope per driver. rows: (u, motor, y)."""
    sse = 0.
    slopes = {}
    for motor in AXES:
        sxx = sxy = 0.
        for u, m, y in rows:
            if m == motor and u > u0:
                x = u - u0
                sxx += x * x
                sxy += x * y
        g = sxy / sxx if sxx > 0. else 0.
        slopes[motor] = g
        for u, m, y in rows:
            if m == motor:
                r = y - g * max(0., u - u0)
                sse += r * r
    return sse, slopes


def hinge_fit(rows):
    """Best contact u0 for rows (u, motor, y): u is the commanded position
    measured toward the end of the axis, y the driver's error off its steady
    lag, sign-corrected so it rises after contact. Every read counts, the
    flat ones too, so the noise near zero doesn't bias it. Returns
    (u0, slopes per driver in counts/mm, rms residual in counts)."""
    us = [u for u, _, _ in rows]
    lo, hi = min(us), max(us)
    best = None
    step = 0.01
    u0 = lo
    while u0 <= hi:
        sse, _ = _hinge_sse(rows, u0)
        if best is None or sse < best[0]:
            best = (sse, u0)
        u0 += step
    centre = best[1]
    u0 = centre - step
    while u0 <= centre + step:
        sse, _ = _hinge_sse(rows, u0)
        if sse < best[0]:
            best = (sse, u0)
        u0 += 0.0005
    sse, slopes = _hinge_sse(rows, best[1])
    return best[1], slopes, math.sqrt(sse / len(rows))


def analyse(reads, base_window, d, mm_per_count, stop_pt=None, level=60,
            window=0.5):
    """reads: dicts with pt, motor, raw, c (commanded axis position), p
    (progress along the tap, mm). Returns a result dict; 'contact' is None
    with a 'why' when the tap can't be trusted."""
    res = {'contact': None, 'why': None, 'slopes': {}, 'n_fit': 0,
           'sigma': {}, 'base': {}, 'peak': 0, 'resid': 0.}
    if stop_pt is not None:
        reads = [r for r in reads if r['pt'] <= stop_pt]
    for motor in AXES:
        base = [r['raw'] for r in reads if r['motor'] == motor
                and base_window[0] <= r['p'] <= base_window[1]]
        if len(base) < MIN_BASELINE:
            res['why'] = ("only %d steady reads of the %s driver before"
                          " contact" % (len(base), motor.upper()))
            return res
        res['base'][motor] = median(base)
        res['sigma'][motor] = robust_sigma(base)
    used = [r for r in reads if r['p'] >= BASELINE_START]
    # Each driver's error rises one way or the other after contact (CoreXY:
    # same way for X, opposite for Y). Take the sign from its last reads.
    sign = {}
    for motor in AXES:
        devs = [r['raw'] - res['base'][motor] for r in used
                if r['motor'] == motor][-3:]
        sign[motor] = 1. if sum(devs) >= 0. else -1.
    rows = []
    for r in used:
        dev = r['raw'] - res['base'][r['motor']]
        res['peak'] = max(res['peak'], abs(dev))
        rows.append((d * r['c'], r['motor'], sign[r['motor']] * dev))
    if len(rows) < MIN_BASELINE + MIN_FIT:
        res['why'] = "only %d reads in the tap" % (len(rows),)
        return res
    # The home is where the push reaches `level` counts, like a probe that
    # triggers at a set force - not where it began (X's end creeps up first,
    # then climbs; the onset is its least repeatable part). The push is the
    # two drivers' errors ADDED: on CoreXY both drivers carry the load at
    # either end, but how it splits between them varies tap to tap
    # (2026-12-02: on some taps one driver barely moved). Taking either
    # driver alone, or only the ones that reached a level, changed what
    # "contact" meant from tap to tap - Y taps decided by one driver read
    # 0.1-0.2 mm high. The sum is defined the same way every time.
    #
    # Each driver gets a straight line through its reads over the last
    # `window` mm before the stop - the same stretch of the climb every tap,
    # ~10 reads each - and the home is where the two lines' sum crosses the
    # level.
    u_stop = max(u for u, _, _ in rows)
    lines = {}
    sq = 0.
    n_sq = 0
    for motor in AXES:
        pts = [(u, y) for u, m, y in rows
               if m == motor and u >= u_stop - window]
        if len(pts) < MIN_WINDOW:
            res['why'] = ("only %d reads of the %s driver in the last %.1f"
                          " mm" % (len(pts), motor.upper(), window))
            return res
        um = mean([u for u, _ in pts])
        ym = mean([y for _, y in pts])
        suu = sum((u - um) ** 2 for u, _ in pts)
        if suu <= 0.:
            res['why'] = "the %s driver's reads didn't move" % (
                motor.upper(),)
            return res
        b = sum((u - um) * (y - ym) for u, y in pts) / suu
        a = ym - b * um
        lines[motor] = (a, b)
        res['slopes'][motor] = b * mm_per_count
        for u, y in pts:
            sq += (y - (a + b * u)) ** 2
            n_sq += 1
    res['n_fit'] = n_sq
    res['resid'] = math.sqrt(sq / n_sq)
    a_sum = sum(a for a, _ in lines.values())
    b_sum = sum(b for _, b in lines.values())
    res['slope_sum'] = b_sum * mm_per_count
    if not SLOPE_RANGE[0] <= res['slope_sum'] <= SLOPE_RANGE[1]:
        res['why'] = ("the drivers' error rose %.3f mm per mm commanded"
                      " together, not like the end of the axis"
                      % (res['slope_sum'],))
        return res
    u_level = (level - a_sum) / b_sum
    # The crossing must fall on the stretch that was fitted, not be
    # extrapolated from it.
    if not u_stop - window - 0.1 <= u_level <= u_stop + 0.05:
        res['why'] = ("the %d-count crossing fell %.2f mm from the stop,"
                      " outside the %.1f mm fitted" % (
                          level, u_stop - u_level, window))
        return res
    res['contact'] = d * u_level
    return res


class Sampler:
    """Reads both drivers' position error, one request in flight, while a
    tap moves; stops the tap's homing move when the error climbs. With
    moving=False it only collects resting reads."""

    def __init__(self, home, rail, axis, approach, stop_counts, read_point,
                 moving=True):
        self.home = home
        self.reactor = home.reactor
        self.rail = rail
        self.axis = axis
        self.moving = moving
        self.approach = approach
        self.stop_counts = stop_counts
        self.read_point = read_point
        self.mcu = rail.get_steppers()[0].get_mcu()
        self.reads = []
        self.waiting = None
        self.turn = 0
        self.silent = 0
        self.stopped = None
        self.stop_pt = None
        self.start_c = None
        self.base = {}
        self.first = {}
        self.dev = {}               # each driver's latest |error| off its lag
        self.timer = None
        self.trsyncs = None

    def start(self, endstop=None):
        if endstop is not None:
            self.trsyncs = self.home.trsyncs_of(endstop)
        self.timer = self.reactor.register_timer(self._tick,
                                                 self.reactor.NOW)

    def finish(self):
        if self.timer is not None:
            self.reactor.unregister_timer(self.timer)
            self.timer = None
        self.waiting = None

    def stop(self, reason, eventtime):
        if self.stopped is not None:
            return
        self.stopped = reason
        self.stop_pt = self.mcu.estimated_print_time(eventtime)
        for trsync in self.trsyncs or ():
            trsync._trsync_trigger_cmd.send(
                [trsync.get_oid(), trsync.REASON_HOST_REQUEST])

    def on_reply(self, motor, value, now):
        waiting = self.waiting
        if waiting is None or waiting[0] != motor:
            return
        self.waiting = None
        self.silent = 0
        # Ask the other driver straight away.
        if self.timer is not None:
            self.reactor.update_timer(self.timer, self.reactor.NOW)
        if not self.moving:
            self.reads.append({'motor': motor, 'raw': value})
            return
        sent = waiting[1]
        pt = self.mcu.estimated_print_time(
            sent + self.read_point * (now - sent))
        c = self.home.coord_at(self.axis, pt)
        if self.start_c is None:
            self.start_c = c
        p = abs(c - self.start_c)
        self.reads.append({'pt': pt, 'motor': motor, 'raw': value, 'c': c,
                           'p': p})
        self.first.setdefault(motor, value)
        if self.stopped is not None:
            return
        arm_from = self.approach - ARM_BEFORE
        if p < arm_from:
            if BASELINE_START <= p:
                self.base.setdefault(motor, []).append(value)
            # Before the stop arms, only a large error stops the tap: the
            # carriage met something early. Its limit plus the ~20 ms to stop
            # must stay inside half a cycle (512), like the armed stop.
            if abs(value - self.first[motor]) > EARLY_LIMIT(self.stop_counts):
                self.stop('early', now)
            return
        base = self.base.get(motor)
        if not base or len(base) < MIN_BASELINE:
            self.stop('no baseline', now)
            return
        # Stop on the summed push, the quantity the home is measured from.
        self.dev[motor] = abs(value - median(base))
        if sum(self.dev.values()) >= self.stop_counts:
            self.stop('contact', now)

    def _tick(self, eventtime):
        # Runs once per reply - on_reply wakes it - and otherwise only when
        # a reply is overdue. (Version 8 polled every 1 ms instead: 5 minutes
        # of taps kept Klipper's main loop 46 % busy, 2026-12-02, and
        # main-loop stalls are what made this machine's layers shift.)
        if self.waiting is not None:
            due = self.waiting[1] + READ_TIMEOUT
            if eventtime < due:
                return due
            self.waiting = None
            self.silent += 1
            if self.moving and self.silent >= SILENT_LIMIT \
                    and self.stopped is None:
                self.stop('silent', eventtime)
        motor = AXES[self.turn % 2]
        self.turn += 1
        self.waiting = (motor, eventtime)
        self.home.send_query(motor)
        return eventtime + READ_TIMEOUT


class QidiHome:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.name = config.get_name()
        self.enable_default = config.getboolean('enable', True)
        self.recovery = config.getboolean('recovery', True)
        self.speed = config.getfloat('speed', 2., above=0., maxval=5.)
        self.taps = config.getint('taps', 3, minval=3, maxval=6)
        # The tap starts approach mm out; its first ARM_BEFORE-plus mm give
        # the drivers' steady lag, so contact must come after that.
        self.approach = config.getfloat('approach', 4.0, minval=3.0,
                                        maxval=6.)
        self.margin = config.getfloat('margin', 1.0, minval=0.3, maxval=2.)
        # The tap stops when the two drivers' errors add up to this. Each
        # driver nears full torque at 256 counts (a quarter cycle); even if
        # one driver takes all of 90 it is at about a third of that.
        self.stop_counts = config.getint('stop_counts', 90, minval=40,
                                         maxval=200)
        # The home is where the summed push reaches this many counts...
        self.level = config.getint('level_counts', 60, minval=20,
                                   maxval=190)
        # ...fitted over this much of the climb before the stop.
        self.window = config.getfloat('window', 0.5, minval=0.2, maxval=1.0)
        if self.level > self.stop_counts - 10:
            raise config.error("%s: level_counts must be at least 10 below"
                               " stop_counts" % (config.get_name(),))
        # The home is set this far from the fitted contact. 0 puts
        # position_endstop at the contact itself; QIDI_HOME_TEST reports
        # how far that is from Valve Oil's home, to keep the old origin.
        self.offsets = [config.getfloat('offset_x', 0., minval=-3.,
                                        maxval=3.),
                        config.getfloat('offset_y', 0., minval=-3.,
                                        maxval=3.)]
        # Where the other axis stands while each axis is tapped. Each end's
        # contact moves with the other axis (2026-12-02: Y's by ~0.2 mm
        # over 20 mm of X near the right end), so every tap of an axis -
        # G28, MODE=TAPS, slip recovery - is made from the same place. The
        # defaults are where Valve Oil's own G28 leaves it: X taps at Y 33
        # (Y's tap back-off, 3, plus Valve Oil's 30 mm Y back-off), Y's
        # final taps at X 388 (X's tap back-off).
        self.tap_at = [config.getfloat('x_tap_y', None),
                       config.getfloat('y_tap_x', None)]
        self.read_point = config.getfloat('read_point', 0.5, minval=0.,
                                          maxval=1.)
        self.current = config.get('current', 'run').lower()
        self.backoff_speed = config.getfloat('backoff_speed', 20., above=0.,
                                             maxval=100.)
        self.tolerance = config.getfloat('tolerance', 0.12, above=0.,
                                         maxval=1.)
        self.find_tolerance = config.getfloat('find_tolerance', 1.5, above=0.,
                                              maxval=3.)
        self.retries = config.getint('retries', 3, minval=1, maxval=5)
        self.hop = config.getfloat('hop', 2.0, minval=0., maxval=10.)
        self.retract = config.getfloat('retract', 0.8, minval=0., maxval=5.)
        self.prime = config.getfloat('prime', 1.5, minval=0., maxval=10.)
        self.max_recoveries = config.getint('max_recoveries', 3, minval=1,
                                            maxval=10)
        if self.current not in ('run', 'homing'):
            raise config.error("%s: current must be run or homing"
                               % (self.name,))
        # The steady-lag window must leave room before the stop arms.
        if self.approach - ARM_BEFORE < BASELINE_START + 0.5:
            raise config.error("%s: approach must be at least %.1f"
                               % (self.name,
                                  ARM_BEFORE + BASELINE_START + 0.5))
        self.gcode = self.printer.lookup_object('gcode')
        self.toolhead = None
        self.cl = None
        self.addrs = {}
        self.sampler = None
        self.override = None
        self.inner_name = None
        self.inner_prev = None
        self.recover_prev = None
        self.hooked = False
        self.tapping = False
        self._fit_failed = False
        self._y_tapped = False
        # Axes whose frame comes from this module's taps. Valve Oil sets X
        # and Y to a made-up 150 at the start of every home, and Klipper
        # then calls them homed, so "homed" can't be trusted to drive an
        # axis to a place - only an axis tapped since the last G28 began.
        self.referenced = set()
        self.last = {}           # axis letter -> result of its last taps
        self.last_probe = None
        self.recoveries = 0
        self.recovery_print = None
        self.last_recovery = None
        for motor in AXES:
            self.printer.register_event_handler('cl:' + motor,
                                                self._make_rx(motor))
        self.printer.register_event_handler('klippy:ready', self._ready)
        for cmd in ('QIDI_HOME_PROBE', 'QIDI_HOME_TEST', 'QIDI_HOME_ENABLE',
                    'QIDI_SLIP_RECOVER'):
            self.gcode.register_command(
                cmd, getattr(self, 'cmd_' + cmd),
                desc=getattr(self, 'cmd_' + cmd + '_help'))

    # ------------------------------------------------------------ startup
    def _ready(self):
        self.toolhead = self.printer.lookup_object('toolhead')
        cl = self.printer.lookup_object('cl_interface', None)
        addrs = getattr(cl, 'name2addr', None)
        if callable(getattr(cl, 'send_command', None)) \
                and isinstance(addrs, dict) \
                and all(m in addrs for m in AXES):
            self.cl = cl
            self.addrs = {m: addrs[m] for m in AXES}
        else:
            logging.warning("qidi_home: no QIDI closed-loop X/Y drivers on"
                            " the servo bus; taps are off")
            return
        self._hook_homing()
        if self.recovery:
            self._hook_recovery()

    def _handlers(self):
        return getattr(self.gcode, 'ready_gcode_handlers', {})

    def _hook_homing(self):
        """Wrap the command that runs Valve Oil's homing_override: the
        renamed G28 its own script calls for each axis."""
        # Only on Valve Oil. Stock QIDI firmware also has a homing_override
        # and the same servo bus, but its homing sequence has never been
        # tapped after, and the tap places assume Valve Oil's back-offs.
        if not any(n in self._handlers() for n in VO_HOMING_MACROS):
            logging.warning("qidi_home: Valve Oil's homing (%s) not found;"
                            " X/Y taps are off" % ', '.join(VO_HOMING_MACROS))
            return
        override = self.printer.lookup_object('homing_override', None)
        cmd = getattr(override, 'cmd_G28', None)
        if cmd is None or not hasattr(override, 'in_script'):
            logging.warning("qidi_home: no [homing_override] to hook; X/Y"
                            " taps are off")
            return
        name = None
        for key, func in list(self._handlers().items()):
            if func == cmd:
                name = key
                break
        if name is None:
            logging.warning("qidi_home: homing_override's G28 is not"
                            " registered under any name; X/Y taps are off")
            return
        self.override = override
        self.inner_name = name
        self.inner_prev = self.gcode.register_command(name, None)
        self.gcode.register_command(
            name, self._inner_G28,
            desc="Valve Oil's homing, with qidi_home's soft X/Y taps")
        self.hooked = True
        logging.info("qidi_home: hooked %s; %d taps at %.1f mm/s, stop at %d"
                     " counts", name, self.taps, self.speed, self.stop_counts)

    def _hook_recovery(self):
        if RECOVER_MACRO not in self._handlers():
            logging.warning("qidi_home: %s not found; Valve Oil's slip"
                            " recovery is left as it is", RECOVER_MACRO)
            return
        self.recover_prev = self.gcode.register_command(RECOVER_MACRO, None)
        self.gcode.register_command(
            RECOVER_MACRO, self._vo_recover,
            desc="Slip recovery by qidi_home: home X/Y, wipe, resume")
        logging.info("qidi_home: %s now homes X/Y instead of correcting in"
                     " place", RECOVER_MACRO)

    def _enabled(self):
        variables = self.printer.lookup_object('save_variables', None)
        if variables is not None:
            try:
                saved = variables.get_status(0.).get('variables', {})
            except Exception:
                saved = {}
            if ENABLE_VARIABLE in saved:
                return bool(saved[ENABLE_VARIABLE])
        return self.enable_default

    # ------------------------------------------------------------- bus
    def _make_rx(self, motor):
        def handler(data):
            sampler = self.sampler
            if sampler is None:
                return
            try:
                parsed = parse_reply(data)
                if parsed is None or parsed[0] != self.addrs.get(motor):
                    return
                sampler.on_reply(motor, parsed[1], self.reactor.monotonic())
            except Exception:
                logging.exception("qidi_home: reply handling failed")
        return handler

    def send_query(self, motor):
        addr = self.addrs[motor]
        self.cl.send_command(addr, query_frame(addr))

    @staticmethod
    def trsyncs_of(mcu_endstop):
        """The trsyncs that stop this endstop's homing move."""
        endstop = getattr(mcu_endstop, 'mcu_endstop', mcu_endstop)
        trsyncs = getattr(getattr(endstop, '_dispatch', None), '_trsyncs',
                          None)
        return list(trsyncs) if trsyncs else None

    def coord_at(self, axis, print_time):
        """The commanded axis position at print_time, from step history, in
        the frame the toolhead uses now."""
        kin = self.toolhead.get_kinematics()
        spos = {}
        for s in kin.get_steppers():
            spos[s.get_name()] = s.mcu_to_commanded_position(
                s.get_past_mcu_position(print_time))
        return kin.calc_position(spos)[axis]

    # -------------------------------------------------------------- hook
    def _inner_G28(self, gcmd):
        inner = bool(getattr(self.override, 'in_script', False))
        if not inner:
            # A new G28: nothing has been tapped in it yet, and Valve Oil is
            # about to replace both frames with made-up ones.
            self._y_tapped = False
            self.referenced.clear()
        self.inner_prev(gcmd)
        if not inner or self.tapping or not self._enabled():
            return
        # Valve Oil homes Y, then X, each in its own call; take any order a
        # combined call might use the same way.
        for axis in (1, 0):
            if gcmd.get('XY'[axis], None) is not None:
                self.home_taps(axis, gcmd.error)
                if axis == 1:
                    self._y_tapped = True
        # Valve Oil's fast X touch pushes past half a step cycle and a driver
        # loses one - the Y driver, on every X home measured 2026-12-02 (its
        # resting error ~2040 -> ~3040 between the two touches). On CoreXY
        # one driver's cycle moves Y as well as X. X is set after it; Y was
        # set before it, so Y is tapped again now. Only when Y was tapped
        # earlier in this same G28: a Y frame from anywhere else (an X-only
        # home sets Y to a made-up 150) is not safe to drive toward the end.
        if gcmd.get('X', None) is not None and self._y_tapped:
            self._y_tapped = False
            first = dict(self.last.get('y', {}))
            shift = self.home_taps(1, gcmd.error)
            r = self.last.get('y', {})
            r['retap_shift'] = shift
            if 'vs_vo' in first:
                r['vs_vo'] = first['vs_vo']
            logging.info("qidi_home: Y tapped again after X: moved %+.4f mm",
                         shift)

    # -------------------------------------------------------------- taps
    def _run(self, lines):
        self.gcode.run_script_from_command('\n'.join(lines))

    def _rail(self, axis):
        return self.toolhead.get_kinematics().rails[axis]

    def _homing_state(self, axis):
        state = _homing_module().Homing(self.printer)
        state.set_axes([axis])
        return state

    def _set_current(self, current, homing):
        if current != 'homing':
            return
        value = 1 if homing else 2
        self._run(('M400', 'SET_HOMING_STATE STEPPER=y VALUE=%d' % value,
                   'G4 P50', 'SET_HOMING_STATE STEPPER=x VALUE=%d' % value,
                   'G4 P50'))

    def _back_off(self, axis, rail):
        hi = rail.get_homing_info()
        d = 1. if hi.positive_dir else -1.
        back = list(self.toolhead.get_position())
        back[axis] = hi.position_endstop - d * self.approach
        self.toolhead.manual_move(back, self.backoff_speed)
        self.toolhead.wait_moves()

    def _rest_errors(self, rail):
        """Each driver's resting position error (median of a few reads), for
        the before/after slip check. A driver that doesn't answer is left
        out."""
        sampler = Sampler(self, rail, 0, self.approach, self.stop_counts,
                          self.read_point, moving=False)
        self.sampler = sampler
        now = self.reactor.monotonic()
        deadline = now + 1.0
        try:
            sampler.start()
            while now < deadline:
                counts = [sum(1 for r in sampler.reads if r['motor'] == m)
                          for m in AXES]
                if min(counts) >= REST_READS:
                    break
                now = self.reactor.pause(now + 0.005)
        finally:
            sampler.finish()
            self.sampler = None
        out = {}
        for m in AXES:
            vals = [r['raw'] for r in sampler.reads if r['motor'] == m]
            if vals:
                out[m] = median(vals)
        return out

    def tap_retry(self, axis, error):
        """A tap, redone up to FIT_TRIES times when only its fit failed.
        Slips, silent drivers and early stops fail at once."""
        for attempt in range(1, FIT_TRIES + 1):
            self._fit_failed = False
            try:
                return self.tap(axis, error)
            except self.printer.command_error as e:
                if not self._fit_failed or attempt == FIT_TRIES:
                    raise
                logging.info("qidi_home: retrying the %s tap (%s)",
                             AXES[axis].upper(), e)

    def tap(self, axis, error, speed=None, current=None, keep=False):
        """One tap from approach mm out; returns its analysis, with
        'contact' in the current frame. Always backs off afterwards, and
        fails if a driver lost a step cycle during it."""
        speed = speed or self.speed
        current = current or self.current
        th = self.toolhead
        rail = self._rail(axis)
        hi = rail.get_homing_info()
        pe = hi.position_endstop
        d = 1. if hi.positive_dir else -1.
        mcu_endstop = rail.get_endstops()[0][0]
        letter = AXES[axis].upper()
        rd = rail.get_steppers()[0].get_rotation_distance()[0]
        mm_per_count = rd / COUNTS_PER_TURN
        self._back_off(axis, rail)
        before = self._rest_errors(rail)
        self._set_current(current, True)
        # Aim margin past position_endstop. Shift the frame so that target
        # is still inside the axis range; set_position moves nothing, and the
        # frame is put back exactly afterwards.
        k = d * self.margin
        cur = list(th.get_position())
        cur[axis] -= k
        th.set_position(cur)
        target = list(cur)
        target[axis] = pe
        sampler = Sampler(self, rail, axis, self.approach + 0.,
                          self.stop_counts, self.read_point)
        hmove = _homing_module().HomingMove(
            self.printer, [(mcu_endstop, 'qidi_tap_' + AXES[axis])])
        self.sampler = sampler
        failed = None
        try:
            sampler.start(mcu_endstop)
            hmove.homing_move(target, speed, probe_pos=True,
                              check_triggered=False)
        except self.printer.command_error as e:
            failed = str(e)
        finally:
            sampler.finish()
            self.sampler = None
            now = list(th.get_position())
            now[axis] += k
            th.set_position(now)
            try:
                self._set_current(current, False)
            finally:
                self._back_off(axis, rail)
        after = self._rest_errors(rail)
        slips = {m: int(round((after[m] - before[m]) / float(CYCLE)))
                 for m in AXES if m in before and m in after
                 and abs(after[m] - before[m]) > SLIP_COUNTS}
        # Every read back onto the path in the restored frame.
        for r in sampler.reads:
            r['c'] = self.coord_at(axis, r['pt'])
        res = analyse(sampler.reads, (BASELINE_START,
                                      self.approach - ARM_BEFORE),
                      d, mm_per_count, sampler.stop_pt, self.level,
                      self.window)
        res.update({'stopped': sampler.stopped, 'reads': len(sampler.reads),
                    'speed': speed, 'current': current, 'pe': pe,
                    'rest_before': before, 'rest_after': after,
                    'slips': slips})
        if keep:
            res['trace'] = sampler.reads
        self._last_res = res
        if slips:
            raise error("qidi_home: during the %s tap %s. The position is"
                        " lost - home X and Y again." % (letter, ', '.join(
                            "the %s driver slipped %+d step cycle(s)"
                            % (m.upper(), n) for m, n in sorted(
                                slips.items()))))
        if failed is not None:
            raise error("qidi_home: %s tap failed: %s" % (letter, failed))
        if sampler.stopped is None:
            raise error("qidi_home: the %s tap went %.1f mm past the fast home"
                        " without the drivers' error rising. Nothing was"
                        " touched - check the end of the axis."
                        % (letter, self.margin))
        if sampler.stopped != 'contact':
            raise error("qidi_home: the %s tap stopped (%s) before a clean"
                        " contact" % (letter, sampler.stopped))
        if res['contact'] is None:
            self._save_trace(letter, dict(res, trace=sampler.reads),
                             prefix='fail')
            self._fit_failed = True
            raise error("qidi_home: the %s tap's contact couldn't be fitted:"
                        " %s" % (letter, res['why']))
        logging.info("qidi_home: %s tap %.1f mm/s: contact %.4f (pe %+.4f),"
                     " slopes %s, %d pts after, resid %.1f counts, peak %d,"
                     " sigma %s", letter, speed, res['contact'],
                     res['contact'] - pe,
                     {m: round(g, 3) for m, g in res['slopes'].items()},
                     res['n_fit'], res['resid'], res['peak'], res['sigma'])
        return res

    def home_taps(self, axis, error):
        """Soft taps after Valve Oil's home of one axis; re-sets the axis
        from their mean contact. Raises error() on anything doubtful."""
        th = self.toolhead
        rail = self._rail(axis)
        # Where the contact is expected in Valve Oil's frame, and where it is
        # put in the new one.
        pe = rail.get_homing_info().position_endstop + self.offsets[axis]
        letter = AXES[axis].upper()
        self._place_other(axis)
        state = self._homing_state(axis)
        self.tapping = True
        self.printer.send_event('homing:home_rails_begin', state, [rail])
        try:
            first = self.tap_retry(axis, error)['contact']
            if abs(first - pe) > self.find_tolerance:
                raise error(
                    "qidi_home: the first %s tap found contact %.3f mm from"
                    " where Valve Oil's home puts it (limit %.1f). Something"
                    " may be in the way - check the toolhead's path, then"
                    " home again." % (letter, first - pe,
                                      self.find_tolerance))
            for attempt in range(1, self.retries + 1):
                finals = [self.tap_retry(axis, error)['contact']
                          for _ in range(self.taps - 1)]
                logging.info("qidi_home: %s contacts %.4f | %s (spread %.4f,"
                             " attempt %d)", letter, first,
                             ' '.join('%.4f' % f for f in finals),
                             spread(finals), attempt)
                if spread(finals) <= self.tolerance:
                    break
            else:
                raise error(
                    "qidi_home: the %s taps disagreed by %.3f mm (limit"
                    " %.3f), %d times. Check the %s belts and the end of the"
                    " axis, then home again."
                    % (letter, spread(finals), self.tolerance, self.retries,
                       letter))
            shift = mean(finals) - pe
            if abs(shift) > self.find_tolerance:
                raise error("qidi_home: the %s taps sit %.3f mm from the"
                            " fast home (limit %.1f)."
                            % (letter, shift, self.find_tolerance))
            # The mean contact becomes position_endstop + offset.
            now = list(th.get_position())
            now[axis] -= shift
            th.set_position(now)
            self.last[AXES[axis]] = {
                'first': first - pe, 'finals': [f - pe for f in finals],
                'spread': spread(finals), 'shift': shift,
                'vs_vo': shift + self.offsets[axis], 'attempts': attempt}
            self.referenced.add(AXES[axis])
        finally:
            self.tapping = False
            self.printer.send_event('homing:home_rails_end', state, [rail])
        return shift

    def tap_place(self, axis):
        """Where the other axis stands while `axis` is tapped."""
        other = 1 - axis
        if self.tap_at[axis] is not None:
            return self.tap_at[axis]
        hi = self._rail(other).get_homing_info()
        d = 1. if hi.positive_dir else -1.
        place = hi.position_endstop - d * self.approach
        if other == 1:
            place -= d * 30.        # Valve Oil's Y back-off before X homes
        return place

    def _place_other(self, axis):
        """Move the other axis to where `axis` is always tapped from, if
        its frame is one this module set; else leave it (the first Y taps of
        a G28 run before X has any real frame - the re-tap after X is the
        one that sets Y)."""
        other = 1 - axis
        if AXES[other] not in self.referenced:
            return
        pos = list(self.toolhead.get_position())
        place = self.tap_place(axis)
        if abs(pos[other] - place) < 1e-6:
            return
        pos[other] = place
        self.toolhead.manual_move(pos, self.backoff_speed)
        self.toolhead.wait_moves()

    # -------------------------------------------------- frame bookkeeping
    def _quiet_rest(self):
        """Both drivers' resting errors, with Valve Oil's monitor paused so
        it isn't reading the bus at the same time."""
        rail = self._rail(1)
        state = self._homing_state(1)
        state.set_axes([])
        self.printer.send_event('homing:home_rails_begin', state, [rail])
        try:
            return self._rest_errors(rail)
        finally:
            self.printer.send_event('homing:home_rails_end', state, [rail])

    def _snapshot(self, rest=None):
        kin = self.toolhead.get_kinematics()
        steps = {s.get_name(): s.get_mcu_position()
                 for s in kin.get_steppers()
                 if s.get_name() in ('stepper_x', 'stepper_y')}
        return steps, list(self.toolhead.get_position()), rest

    def _frame_change(self, snap, rest_now=None):
        """How far the X/Y frame moved since snap: where the point that was
        called snap's position is called now, minus snap's position.

        By step counts alone this also counts any whole step cycle a driver
        lost in between - the steps stay, the carriage doesn't. Given both
        drivers' resting errors then and now, it follows the carriage
        instead: the driver's position is its commanded position minus its
        error (as Valve Oil's own correction takes it), so a cycle lost is a
        change in error, taken back out here."""
        steps, pos, rest_then = snap
        kin = self.toolhead.get_kinematics()
        spos = {}
        for s in kin.get_steppers():
            name = s.get_name()
            if name in steps:
                cp = s.mcu_to_commanded_position(steps[name])
                m = name[-1]
                if rest_then and rest_now and m in rest_then \
                        and m in rest_now:
                    rd = s.get_rotation_distance()[0]
                    cp -= (rest_then[m] - rest_now[m]) * rd / COUNTS_PER_TURN
                spos[name] = cp
            else:
                spos[name] = s.get_commanded_position()
        new = kin.calc_position(spos)
        return new[0] - pos[0], new[1] - pos[1]

    # --------------------------------------------------------- commands
    def _not_printing(self, gcmd, what):
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.get_status(
                self.reactor.monotonic()).get('state') in ('printing',
                                                           'paused'):
            raise gcmd.error("%s: not while a print is running" % (what,))

    cmd_QIDI_HOME_PROBE_help = ("One soft tap on a homed X or Y, with the"
                                " drivers' error trace saved")

    def cmd_QIDI_HOME_PROBE(self, gcmd):
        self._not_printing(gcmd, 'QIDI_HOME_PROBE')
        if self.cl is None:
            raise gcmd.error("QIDI_HOME_PROBE: no closed-loop drivers found")
        letter = gcmd.get('AXIS').lower()
        if letter not in AXES:
            raise gcmd.error("QIDI_HOME_PROBE: AXIS must be X or Y")
        axis = AXES.index(letter)
        speed = gcmd.get_float('SPEED', self.speed, above=0., maxval=5.)
        current = gcmd.get('CURRENT', self.current).lower()
        if current not in ('run', 'homing'):
            raise gcmd.error("QIDI_HOME_PROBE: CURRENT must be run or homing")
        homed = self.toolhead.get_status(
            self.reactor.monotonic()).get('homed_axes', '')
        if letter not in homed:
            raise gcmd.error("QIDI_HOME_PROBE: home %s first"
                             % (letter.upper(),))
        res = {'contact': None}
        err = None
        self._last_res = res
        # Valve Oil's step-loss monitor reads the same bus and would take a
        # tap's push for a slip: it pauses for homing, so tell it.
        rail = self._rail(axis)
        state = self._homing_state(axis)
        self.tapping = True
        self.printer.send_event('homing:home_rails_begin', state, [rail])
        try:
            self._place_other(axis)
            res = self.tap(axis, gcmd.error, speed, current, keep=True)
        except self.printer.command_error as e:
            err = str(e)
            res = getattr(self, '_last_res', res)
        finally:
            self.tapping = False
            self.printer.send_event('homing:home_rails_end', state, [rail])
        self.last_probe = {k: v for k, v in res.items() if k != 'trace'}
        path = self._save_trace(letter, res)
        lines = ["QIDI_HOME_PROBE %s at %.1f mm/s, %s current, stop at %d"
                 " counts" % (letter.upper(), speed, current,
                              self.stop_counts)]
        if err is not None:
            lines.append("  FAILED: " + err)
        if res.get('contact') is not None:
            lines.append(
                "  contact %+.4f mm from position_endstop | slopes X %.3f,"
                " Y %.3f, together %.3f mm/mm | %d reads, %d in the fitted"
                " window | fit resid %.1f counts" % (
                    res['contact'] - res['pe'],
                    res['slopes'].get('x', 0), res['slopes'].get('y', 0),
                    res.get('slope_sum', 0), res['reads'], res['n_fit'],
                    res['resid']))
        if res.get('sigma'):
            lines.append(
                "  steady error noise X %.1f, Y %.1f counts | peak %d counts"
                " (%.3f mm) | stopped: %s"
                % (res['sigma'].get('x', 0), res['sigma'].get('y', 0),
                   res['peak'], res['peak'] * 39. / COUNTS_PER_TURN,
                   res.get('stopped')))
        if res.get('rest_before') is not None:
            lines.append("  resting error before %s, after %s"
                         % (res['rest_before'], res.get('rest_after')))
        if path:
            lines.append("  trace: " + path)
        gcmd.respond_info('\n'.join(lines))
        if err is not None:
            raise gcmd.error(err)

    def _save_trace(self, letter, res, prefix='probe'):
        trace = res.get('trace')
        if not trace:
            return None
        try:
            os.makedirs(TRACE_DIR, exist_ok=True)
            if prefix == 'fail':
                old = sorted(f for f in os.listdir(TRACE_DIR)
                             if f.startswith('fail_'))
                for f in old[:max(0, len(old) - FAIL_TRACES + 1)]:
                    os.remove(os.path.join(TRACE_DIR, f))
            path = os.path.join(TRACE_DIR, '%s_%s_%s.csv' % (
                prefix, letter.lower(), time.strftime('%Y%m%d_%H%M%S')))
            with open(path, 'w') as f:
                f.write('print_time,motor,raw,commanded,progress\n')
                for r in trace:
                    f.write('%.6f,%s,%d,%.5f,%.5f\n' % (
                        r['pt'], r['motor'], r['raw'], r['c'], r['p']))
            return path
        except OSError:
            logging.exception("qidi_home: trace not saved")
            return None

    cmd_QIDI_HOME_TEST_help = ("Home X/Y COUNT times and report how"
                               " repeatable the soft taps are (MODE=TAPS:"
                               " the taps alone, motors left on)")

    def _test_taps(self, gcmd, count, homed):
        """The tap sets a home ends with - Y, then X - run COUNT times with
        no G28 between, so the motors stay on and the step counts still map
        to the carriage. Each pass re-sets X and Y from its own taps; how far
        that moves the frame from the pass before is the repeatability of
        what sets the home. A full G28 can't be compared this way on this
        machine: Valve Oil switches the X/Y motors off at its start."""
        if 'x' not in self.referenced or 'y' not in self.referenced:
            raise gcmd.error("QIDI_HOME_TEST MODE=TAPS: home X and Y first"
                             " (G28 X Y), with the taps on")
        moves = {'x': [], 'y': []}
        spreads = {'x': [], 'y': []}
        failures = []
        for i in range(count):
            snap = self._snapshot()
            self.last = {}
            line = "taps %d/%d:" % (i + 1, count)
            try:
                # X, then Y - the order a G28 ends with.
                for axis in (0, 1):
                    self.home_taps(axis, gcmd.error)
            except self.printer.command_error as e:
                failures.append(str(e))
                line += "  FAILED - %s" % (e,)
                logging.info("qidi_home: test %s", line)
                gcmd.respond_info(line)
                if len(failures) >= 3:
                    break
                continue
            dx, dy = self._frame_change(snap)
            moves['x'].append(dx)
            moves['y'].append(dy)
            for a in AXES:
                spreads[a].append(self.last[a]['spread'])
                line += "  %s spread %.3f" % (a.upper(),
                                               self.last[a]['spread'])
            line += "  | frame moved X %+.4f Y %+.4f" % (dx, dy)
            logging.info("qidi_home: test %s", line)
            gcmd.respond_info(line)
        out = ["QIDI_HOME_TEST MODE=TAPS, %d passes, %d taps at %.1f mm/s,"
               " %d failed" % (count, self.taps, self.speed, len(failures))]
        for a in AXES:
            m = moves[a]
            if not m:
                out.append("%s: no pass completed" % (a.upper(),))
                continue
            out.append("%s: frame moved sd %.4f mm, mean %+.4f, worst %.4f |"
                       " tap spread mean %.4f max %.4f"
                       % (a.upper(), sd(m), mean(m), max(abs(v) for v in m),
                          mean(spreads[a]), max(spreads[a])))
        for line in out:
            logging.info("qidi_home: test %s", line)
        gcmd.respond_info('\n'.join(out))

    def cmd_QIDI_HOME_TEST(self, gcmd):
        count = gcmd.get_int('COUNT', 5, minval=1, maxval=30)
        self._not_printing(gcmd, 'QIDI_HOME_TEST')
        if not self.hooked:
            raise gcmd.error("QIDI_HOME_TEST: the X/Y taps are not hooked"
                             " into homing - see klippy.log")
        if not self._enabled():
            raise gcmd.error("QIDI_HOME_TEST: taps are switched off"
                             " (QIDI_HOME_ENABLE VALUE=1)")
        th = self.toolhead
        homed = th.get_status(self.reactor.monotonic()).get('homed_axes', '')
        if 'z' in homed and th.get_position()[2] < 5.:
            self._run(('G90', 'G1 Z5 F600'))
        mode = gcmd.get('MODE', 'HOME').upper()
        if mode == 'TAPS':
            return self._test_taps(gcmd, count, homed)
        if mode != 'HOME':
            raise gcmd.error("QIDI_HOME_TEST: MODE must be HOME or TAPS")
        moves = {'x': [], 'y': []}
        spreads = {'x': [], 'y': []}
        shifts = {'x': [], 'y': []}
        was_ours = 'x' in homed and 'y' in homed
        failures = []
        rest = self._quiet_rest()
        for i in range(count):
            snap = self._snapshot(rest)
            self.last = {}
            line = "home %d/%d:" % (i + 1, count)
            try:
                self._run(('G28 X Y',))
            except self.printer.command_error as e:
                rest = self._quiet_rest()
                # Count it and carry on: one doubtful tap shouldn't end the
                # measurement. The next home is not compared with this one.
                failures.append(str(e))
                line += "  FAILED - %s" % (e,)
                logging.info("qidi_home: test %s", line)
                gcmd.respond_info(line)
                was_ours = False
                if len(failures) >= 3:
                    break
                continue
            rest = self._quiet_rest()
            # Where the carriage went, and - for comparison - what the step
            # counts alone say, which includes any cycle a driver lost.
            dx, dy = self._frame_change(snap, rest)
            sx, sy = self._frame_change(snap)
            for a in AXES:
                r = self.last.get(a)
                if r is None:
                    raise gcmd.error("QIDI_HOME_TEST: no %s taps ran"
                                     % (a.upper(),))
                spreads[a].append(r['spread'])
                shifts[a].append(r['vs_vo'])
                line += "  %s spread %.3f, vs Valve Oil %+.3f" % (
                    a.upper(), r['spread'], r['vs_vo'])
            if 'retap_shift' in self.last.get('y', {}):
                line += "  Y re-tap %+.3f" % (self.last['y']['retap_shift'],)
            if was_ours:
                moves['x'].append(dx)
                moves['y'].append(dy)
                line += ("  | frame moved X %+.3f Y %+.3f (by steps alone"
                         " X %+.3f Y %+.3f)" % (dx, dy, sx, sy))
            was_ours = True
            logging.info("qidi_home: test %s", line)
            gcmd.respond_info(line)
        out = ["QIDI_HOME_TEST, %d homes, %d taps at %.1f mm/s, %d failed"
               % (count, self.taps, self.speed, len(failures))]
        if not spreads['x'] or not spreads['y']:
            out.append("   no home completed")
            gcmd.respond_info('\n'.join(out))
            return
        for a in AXES:
            out.append(
                "%s: tap spread mean %.4f max %.4f mm | soft home vs Valve"
                " Oil's %+.3f mm (sd %.3f)"
                % (a.upper(), mean(spreads[a]), max(spreads[a]),
                   mean(shifts[a]), sd(shifts[a])))
            out.append("   to keep Valve Oil's origin: offset_%s: %.3f"
                       % (a, mean(shifts[a])))
            if len(moves[a]) >= 2:
                out.append("   home-to-home: sd %.4f mm, worst %.4f mm"
                           % (sd(moves[a]), max(abs(m) for m in moves[a])))
        if not any(len(moves[a]) >= 2 for a in AXES):
            out.append("   COUNT=3 or more gives home-to-home repeatability")
        for line in out:
            logging.info("qidi_home: test %s", line)
        gcmd.respond_info('\n'.join(out))

    cmd_QIDI_HOME_ENABLE_help = "Switch qidi_home's soft X/Y taps on or off"

    def cmd_QIDI_HOME_ENABLE(self, gcmd):
        value = gcmd.get_int('VALUE', None, minval=0, maxval=1)
        if value is not None:
            self._run(('SAVE_VARIABLE VARIABLE=%s VALUE=%d'
                       % (ENABLE_VARIABLE, value),))
        gcmd.respond_info(
            "qidi_home: soft X/Y taps %s%s" % (
                'ON' if self._enabled() else 'OFF',
                '' if self.hooked else ' (NOT hooked - see klippy.log)'))

    # -------------------------------------------------------- recovery
    def _first(self, names):
        handlers = self._handlers()
        for name in names:
            if name in handlers:
                return name
        return None

    def _print_key(self):
        stats = self.printer.lookup_object('print_stats', None)
        return getattr(stats, 'print_start_time', None)

    def _vo_recover(self, gcmd):
        """Run by Valve Oil's step-loss monitor on a slip mid-print."""
        key = self._print_key()
        if key != self.recovery_print:
            self.recovery_print = key
            self.recoveries = 0
        self.recoveries += 1
        self.recover(gcmd)
        # The monitor allows one recovery per print; allow max_recoveries.
        monitor = self.printer.lookup_object('vo_step_loss_monitor', None)
        if monitor is not None and hasattr(monitor, 'recoveries') \
                and self.recoveries < self.max_recoveries:
            monitor.recoveries = 0

    cmd_QIDI_SLIP_RECOVER_help = ("Recover from an X/Y slip: lift, home X/Y"
                                  " with the soft taps, wipe, return")

    def cmd_QIDI_SLIP_RECOVER(self, gcmd):
        stats = self.printer.lookup_object('print_stats', None)
        state = stats.get_status(self.reactor.monotonic()).get('state') \
            if stats is not None else None
        if state != 'printing' and not gcmd.get_int('TEST', 0):
            raise gcmd.error("QIDI_SLIP_RECOVER: no print running (TEST=1"
                             " runs it anyway)")
        self.recover(gcmd)

    def recover(self, gcmd):
        th = self.toolhead
        now = self.reactor.monotonic()
        homed = th.get_status(now).get('homed_axes', '')
        if 'z' not in homed:
            raise gcmd.error("qidi_home: Z isn't homed, so the nozzle can't"
                             " be lifted safely; not recovering")
        if not self.hooked or not self._enabled():
            raise gcmd.error("qidi_home: the soft X/Y taps aren't active, so"
                             " a recovery home wouldn't match the print's"
                             " start; not recovering")
        extruder = self.printer.lookup_object(
            th.get_status(now).get('extruder', 'extruder'))
        est = extruder.get_status(now)
        hot = bool(est.get('can_extrude'))
        target = float(est.get('target', 0.))
        zmax = th.get_status(now).get('axis_maximum', [0, 0, 1e9])[2]
        hop = max(0., min(self.hop, zmax - th.get_position()[2]))
        gpos = self.printer.lookup_object('gcode_move').get_status(
            now)['gcode_position']
        trash = self._first(TRASH_MACROS)
        wipe_drop = self._first(WIPE_DROP_MACROS)
        wipe = self._first(WIPE_MACROS)
        drop = self._first(DROP_MACROS)
        leave = self._first(LEAVE_MACROS)
        gcmd.respond_info("qidi_home: slip - homing X/Y with the soft taps,"
                          " then wiping and carrying on")
        self._run(('SAVE_GCODE_STATE NAME=%s' % RECOVER_STATE, 'M83'))
        if hot and self.retract:
            self._run(('G1 E-%.3f F1800' % self.retract,))
        if hop:
            self._run(('G91', 'G1 Z%.3f F600' % hop, 'G90'))
        # What slipped, as Valve Oil's monitor measured it - read before the
        # home, which clears it. (Comparing step counts across the G28 can't
        # say: Valve Oil switches the X/Y motors off inside every home.)
        slipped = self._slipped_cycles()
        self._run(('G28 X Y',))
        if trash is not None:
            self._run((trash,))
            if target > 0.:
                self._run(('M109 S%.1f' % target,))
            if hot and self.retract + self.prime > 0.:
                self._run(('M83', 'G1 E%.3f F300'
                           % (self.retract + self.prime)))
            if wipe_drop is not None:
                self._run((wipe_drop,))
            else:
                self._run(tuple(m for m in (wipe, drop) if m is not None))
            if leave is not None:
                self._run((leave,))
        else:
            gcmd.respond_info("qidi_home: no chute macro found; homed but"
                              " not wiped")
            if target > 0.:
                self._run(('M109 S%.1f' % target,))
            if hot and self.retract:
                self._run(('M83', 'G1 E%.3f F1800' % self.retract))
        self._run(('G90', 'G1 X%.3f Y%.3f F6000' % (gpos[0], gpos[1]),
                   'RESTORE_GCODE_STATE NAME=%s MOVE=1 MOVE_SPEED=10'
                   % RECOVER_STATE))
        if slipped:
            # CoreXY: X moves both belts the same way, Y opposite ways.
            belt = CYCLE * self._rail(0).get_steppers()[0] \
                .get_rotation_distance()[0] / COUNTS_PER_TURN
            a, b = slipped.get('x', 0), slipped.get('y', 0)
            sx, sy = (a + b) / 2. * belt, (a - b) / 2. * belt
            self.last_recovery = {'cycles': dict(slipped), 'x': sx, 'y': sy}
            msg = ("qidi_home: recovered from a slip of stepper_x %+d,"
                   " stepper_y %+d cycles - about %.2f mm in X and %.2f mm in"
                   " Y - and re-homed" % (a, b, abs(sx), abs(sy)))
        else:
            self.last_recovery = {'cycles': {}, 'x': 0., 'y': 0.}
            msg = ("qidi_home: re-homed and wiped; no slip had been reported"
                   " (a test run)")
        logging.info(msg)
        gcmd.respond_info(msg)

    def _slipped_cycles(self):
        monitor = self.printer.lookup_object('vo_step_loss_monitor', None)
        try:
            status = monitor.get_status(self.reactor.monotonic())
        except Exception:
            return {}
        cycles = status.get('slipped_cycles') or {}
        return {m: int(n) for m, n in cycles.items() if m in AXES and n}

    # ------------------------------------------------------------ status
    def get_status(self, eventtime=None):
        return {'enabled': self._enabled(), 'hooked': self.hooked,
                'last': dict(self.last), 'last_probe': self.last_probe,
                'recoveries': self.recoveries,
                'last_recovery': self.last_recovery}


def load_config(config):
    return QidiHome(config)
