"""Off-printer tests for qidi_home.py - soft X/Y taps sensed by the servo
drivers' position error, and slip recovery that homes with them.

A simulated machine, end to end: each axis ends in a spring, as the Max 4's
do (2026-12-02 traces: error rising ~85 counts/mm on the X tap, ~125 on Y,
starting 1.4 mm and 0.3 mm before Valve Oil's home). Each driver reports its
position error over a fake servo bus with ~10 ms replies, noise, a resting
offset and CoreXY signs; a driver pushed past half a cycle loses one. The
module's real sampler, parser, trsync stop, slip check and fit run against
it. Valve Oil's homing_override is faked the way the real one behaves: G28 ->
renamed handler -> its script calls the renamed handler per axis, in_script
set.
"""
import collections
import os
import random
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from test_flow_ramp import check


class CommandError(Exception):
    pass


HomingInfo = collections.namedtuple(
    'HomingInfo', 'speed position_endstop positive_dir')

ONSET = [400.0, -7.0]          # physical: where each end's spring starts
DEPTH = [1.4, 0.3]             # mm into it Valve Oil's fast touch halts
G = [85., 125.]                # counts of error per mm into the spring
LAGC = 3.                      # counts of following lag while moving
REPLY = 0.010                  # s bus reply time
SIGNS = {0: {'x': 1, 'y': 1}, 1: {'x': 1, 'y': -1}}   # CoreXY
OFFSET = {'x': 22, 'y': 2048}  # resting errors, as read 2026-12-02


class Sim:
    def __init__(self, seed=1):
        self.rng = random.Random(seed)
        self.t = 1000.0
        self.frame = [3.0, -2.0, 0.0, 0.0]   # physical = coord + frame
        self.sframe = [7.0, 4.0, 0.0, 0.0]   # steps/1e6 = coord + sframe
        self.pos = [150.0, 150.0, 10.0, 0.0]
        self.history = {0: [], 1: [], 2: []}
        self.noise = 4.0
        self.wall_shift = [0.0, 0.0]          # moves an end's spring
        self.silent = False
        self.speeds = []
        self.peaks = []
        self.pending = []           # [due, motor, sample time, error]
        self.halted = False
        self.rest = dict(OFFSET)
        self.slipped = []
        self.force_slip = None
        self.moving = None          # (axis, d) while a tap moves
        self.spring = list(G)
        self.gain = {'x': 1., 'y': 1.}   # how much each driver feels it
        self.creep = [None, None]        # (counts/mm, mm) pre-load ramp
        self.cross = [0., 0.]            # mm an end moves per mm of the
                                         # other axis (Y: 0.2 per 20 mm)
        self.taps_from = []              # (axis, other axis coord) per tap
        self.x_touch_loss = False        # Valve Oil's X touch costs the Y
                                         # driver a cycle, as on 2026-12-02

    def physical(self, axis):
        return self.pos[axis] + self.frame[axis]

    def note(self):
        for a in (0, 1, 2):
            self.history[a].append((self.t, self.pos[a] + self.sframe[a]))

    def onset(self, axis):
        other = 1 - axis
        # the end moves with where the other axis physically is, measured
        # from where qidi_home taps it from (X 388 / Y 33 in Valve Oil's
        # frame: physical 396 / -7 + 1.3 + 4 + 30 ...); a fixed reference
        # point is enough for the test
        ref = 396. if other == 0 else 28.
        return (ONSET[axis] + self.wall_shift[axis]
                + self.cross[axis] * (self.physical(other) - ref))

    def error(self, motor):
        """The driver's error (counts, off its resting value) now."""
        err = 0.
        for b in (0, 1):
            d = 1. if b == 0 else -1.
            comp = max(0., d * (self.physical(b) - self.onset(b)))
            err += SIGNS[b][motor] * self.spring[b] * comp * self.gain[motor]
            if self.creep[b] is not None:
                k, length = self.creep[b]
                pre = max(0., d * (self.physical(b) - self.onset(b)) + length)
                err += SIGNS[b][motor] * k * pre * self.gain[motor]
        if self.moving is not None:
            err += SIGNS[self.moving[0]][motor] * LAGC
        if self.force_slip == motor and abs(err) > 20:
            err = 600. if err > 0 else -600.
        if abs(err) > 512:          # past half a cycle: a cycle is lost
            lost = 1024 if err > 0 else -1024
            self.rest[motor] -= lost
            self.slipped.append((motor, lost))
            self.force_slip = None
        return err


class FakeMCU:
    def __init__(self, sim):
        self.sim = sim

    def estimated_print_time(self, t):
        return t


class Stepper:
    def __init__(self, sim, axis):
        self.sim = sim
        self.axis = axis

    def get_name(self):
        return 'stepper_' + 'xyz'[self.axis]

    def get_mcu(self):
        return FakeMCU(self.sim)

    def get_rotation_distance(self):
        return 39.0, 200

    def get_mcu_position(self):
        return round((self.sim.pos[self.axis]
                      + self.sim.sframe[self.axis]) * 1e6)

    def get_past_mcu_position(self, pt):
        hist = self.sim.history[self.axis]
        val = self.sim.pos[self.axis] + self.sim.sframe[self.axis]
        for t, v in reversed(hist):
            if t <= pt:
                val = v
                break
        else:
            if hist:
                val = hist[0][1]
        return round(val * 1e6)

    def mcu_to_commanded_position(self, mcu):
        return mcu / 1e6 - self.sim.sframe[self.axis]

    def get_commanded_position(self):
        return self.sim.pos[self.axis]


class Trsync:
    REASON_HOST_REQUEST = 3

    def __init__(self, sim):
        outer_sim = sim

        class Cmd:
            def send(self, args):
                outer_sim.halted = True
        self._trsync_trigger_cmd = Cmd()

    def get_oid(self):
        return 7


class Endstop:
    def __init__(self, sim):
        self._dispatch = types.SimpleNamespace(_trsyncs=[Trsync(sim)])

    def get_steppers(self):
        return [1]


class Rail:
    def __init__(self, sim, axis):
        self.axis = axis
        self.endstops = [(Endstop(sim), 'stepper_' + 'xy'[axis])]
        self.steppers = [Stepper(sim, axis)]
        if axis == 0:
            self.info = HomingInfo(65., 392.0, True)
        else:
            self.info = HomingInfo(65., -1.0, False)

    def get_homing_info(self):
        return self.info

    def get_endstops(self):
        return self.endstops

    def get_steppers(self):
        return self.steppers


class Kin:
    def __init__(self, sim):
        self.sim = sim
        self.rails = [Rail(sim, 0), Rail(sim, 1)]
        self.steppers = [self.rails[0].steppers[0],
                         self.rails[1].steppers[0], Stepper(sim, 2)]

    def get_steppers(self):
        return self.steppers

    def calc_position(self, spos):
        return [spos['stepper_x'], spos['stepper_y'], spos['stepper_z']]


class Toolhead:
    def __init__(self, sim):
        self.sim = sim
        self.kin = Kin(sim)
        self.homed = 'xyz'

    def get_position(self):
        return list(self.sim.pos)

    def set_position(self, newpos, homing_axes=''):
        for i in range(4):
            delta = self.sim.pos[i] - newpos[i]
            self.sim.frame[i] += delta
            self.sim.sframe[i] += delta
        self.sim.pos = list(newpos)

    def manual_move(self, coord, speed):
        self.sim.t += 0.2
        self.sim.pos = [c if c is not None else p
                        for c, p in zip(coord, self.sim.pos)]
        self.sim.note()

    def wait_moves(self):
        pass

    def get_kinematics(self):
        return self.kin

    def get_status(self, eventtime):
        return {'homed_axes': self.homed, 'extruder': 'extruder',
                'axis_maximum': [392., 410., 400.]}


def reply_bytes(addr, value):
    frame = [0xfb, addr, 0x39] + list(value.to_bytes(4, 'big', signed=True))
    return bytes(frame + [sum(frame) & 0xff])


class FakeHomingModule:
    printer = None

    class Homing:
        def __init__(self, printer):
            self.axes = []

        def set_axes(self, axes):
            self.axes = axes

        def get_axes(self):
            return self.axes

    class HomingMove:
        def __init__(self, printer, endstops):
            self.printer = printer
            self.name = endstops[0][1]
            self.axis = 'xy'.index(self.name[-1])

        def homing_move(self, target, speed, probe_pos=False,
                        check_triggered=True):
            p = self.printer
            sim = p.sim
            a = self.axis
            d = 1. if a == 0 else -1.
            sim.speeds.append(speed)
            sim.taps_from.append((a, round(sim.pos[1 - a], 3)))
            sim.halted = False
            start = sim.t + 0.25           # Klipper's start delay
            c0 = sim.pos[a]
            peak = 0.
            sim.moving = (a, d)
            while not sim.halted and sim.pos[a] != target[a]:
                sim.t = round(sim.t + 0.0005, 6)
                if sim.t >= start:
                    c = c0 + d * speed * (sim.t - start)
                    if d * (c - target[a]) >= 0:
                        c = target[a]
                    sim.pos[a] = c
                sim.note()
                peak = max(peak, max(abs(sim.error(m)) for m in 'xy'))
                p.step()
            sim.moving = None
            p.advance(sim.t + 0.03)        # let in-flight replies land
            sim.peaks.append(peak)
            if not sim.halted and check_triggered:
                raise CommandError("No trigger")
            return list(sim.pos)


class FakeReactor:
    NOW = 0.

    def __init__(self, sim):
        self.sim = sim
        self.timer = None

    def monotonic(self):
        return self.sim.t

    def register_timer(self, cb, when):
        self.timer = cb
        return cb

    def unregister_timer(self, t):
        self.timer = None

    def update_timer(self, t, when):
        FakeHomingModule.printer.next_tick = when

    def pause(self, waketime):
        FakeHomingModule.printer.advance(waketime)
        return self.sim.t


class Bus:
    def __init__(self, sim):
        self.sim = sim
        self.name2addr = {'x': 1, 'y': 3}
        self.sent = 0

    def send_command(self, addr, frame):
        self.sent += 1
        if self.sim.silent:
            return
        motor = {1: 'x', 3: 'y'}[addr]
        # the driver samples its error mid-way through the round trip
        self.sim.pending.append([self.sim.t + REPLY, motor,
                                 self.sim.t + REPLY / 2, None])


class Override:
    """Valve Oil's homing_override: G28 runs a script that calls itself."""
    def __init__(self, printer):
        self.printer = printer
        self.in_script = False
        self.inner_name = 'G28.6245197'

    def cmd_G28(self, gcmd):
        if self.in_script:
            for axis in (0, 1):
                if gcmd.get('XY'[axis], None) is not None:
                    self.real_home(axis)
            return
        self.in_script = True
        try:
            for letter in ('Y', 'X'):
                if gcmd.get(letter, None) is not None or not gcmd.params:
                    self.printer.gcode.dispatch(self.inner_name + ' '
                                                + letter)
        finally:
            self.in_script = False

    def real_home(self, axis):
        # Valve Oil's fast touch halts DEPTH into the end's spring; that halt
        # becomes position_endstop.
        sim = self.printer.sim
        d = 1. if axis == 0 else -1.
        rail = self.printer.toolhead.kin.rails[axis]
        if axis == 0 and sim.x_touch_loss:
            # the Y driver loses a cycle: its error rises 1024 counts and
            # the carriage, not the steps, moves 0.78 mm
            sim.rest['y'] += 1024
            sim.frame[1] -= 1024 * 39. / 51200
        phys = sim.onset(axis) + d * DEPTH[axis]
        sim.pos[axis] = phys - sim.frame[axis]
        newpos = list(sim.pos)
        newpos[axis] = rail.info.position_endstop
        self.printer.toolhead.set_position(newpos)


class GCmd:
    def __init__(self, line):
        parts = line.split()
        self.command = parts[0]
        self.params = {}
        for p in parts[1:]:
            if '=' in p:
                k, v = p.split('=', 1)
                self.params[k] = v
            else:
                self.params[p[0]] = p[1:]
        self.responses = []

    def get(self, key, default='__REQ__'):
        if key in self.params:
            return self.params[key]
        if default == '__REQ__':
            raise CommandError("missing " + key)
        return default

    def get_int(self, key, default=None, minval=None, maxval=None):
        return int(self.params.get(key, default))

    def get_float(self, key, default=None, minval=None, maxval=None,
                  above=None):
        return float(self.params.get(key, default))

    def respond_info(self, msg):
        self.responses.append(msg)

    def error(self, msg):
        return CommandError(msg)


class GCode:
    def __init__(self, printer):
        self.printer = printer
        self.ready_gcode_handlers = {}
        self.lines = []
        self.last = None

    def register_command(self, name, func, desc=None):
        if func is None:
            return self.ready_gcode_handlers.pop(name, None)
        if name in self.ready_gcode_handlers:
            raise CommandError("already registered " + name)
        self.ready_gcode_handlers[name] = func

    def dispatch(self, line):
        g = GCmd(line)
        self.last = g
        h = self.ready_gcode_handlers.get(g.command)
        if h is not None:
            h(g)
        return g

    def run_script_from_command(self, script):
        for line in script.split('\n'):
            self.lines.append(line)
            if line.split()[0] in self.ready_gcode_handlers:
                self.dispatch(line)


class Monitor:
    def __init__(self):
        self.recoveries = 1
        self.slipped = {}

    def get_status(self, eventtime=None):
        return {'slipped_cycles': dict(self.slipped)}


class Obj:
    def __init__(self, status):
        self.status = status

    def get_status(self, eventtime=None):
        return self.status


class Printer:
    command_error = CommandError

    def __init__(self, variables=None, seed=1):
        self.sim = Sim(seed)
        self.reactor = FakeReactor(self.sim)
        self.toolhead = Toolhead(self.sim)
        self.gcode = GCode(self)
        self.override = Override(self)
        self.cl = Bus(self.sim)
        self.monitor = Monitor()
        self.events = []
        self.handlers = {}
        self.qidi = None
        self.next_tick = 0.
        self.objects = {
            'toolhead': self.toolhead, 'gcode': self.gcode,
            'homing_override': self.override, 'cl_interface': self.cl,
            'vo_step_loss_monitor': self.monitor,
            'print_stats': Obj({'state': 'standby'}),
            'extruder': Obj({'can_extrude': True, 'target': 250.}),
            'gcode_move': Obj({'gcode_position': [120., 130., 12., 5.]}),
            'save_variables': Obj({'variables': variables or {}}),
        }
        self.gcode.register_command('G28.6245197', self.override.cmd_G28)
        self.gcode.register_command(
            'G28', lambda g: self.gcode.dispatch(
                'G28.6245197 ' + ' '.join(k + v for k, v in g.params.items())))
        for name in ('_VO_PREP_XY_HOME', '_VO_STEP_LOSS_RECOVER',
                     'OPTIMIZED_MOVE_TO_TRASH',
                     'VO_WIPE_NOZZLE_DROP', '_VO_LEAVE_CHUTE'):
            self.gcode.register_command(name, lambda g: None)

    def get_reactor(self):
        return self.reactor

    def step(self):
        """One 0.5 ms tick: sample, deliver due replies, run the timer."""
        sim = self.sim
        for item in sim.pending:
            if item[3] is None and item[2] <= sim.t:
                item[3] = sim.error(item[1])
        for item in list(sim.pending):
            due, motor, _, err = item
            if due <= sim.t:
                sim.pending.remove(item)
                if err is None:
                    err = sim.error(motor)
                raw = int(round(sim.rest[motor] + err
                                + sim.rng.gauss(0, sim.noise)))
                for cb in self.handlers.get('cl:' + motor, []):
                    cb(reply_bytes(self.cl.name2addr[motor], raw))
        timer = self.reactor.timer
        if timer is not None and sim.t >= self.next_tick:
            self.wakes = getattr(self, 'wakes', 0) + 1
            self.next_tick = timer(sim.t)

    def advance(self, until):
        while self.sim.t < until:
            self.sim.t = round(self.sim.t + 0.0005, 6)
            self.sim.note()
            self.step()

    def lookup_object(self, name, default='__RAISE__'):
        if name in self.objects:
            return self.objects[name]
        if default == '__RAISE__':
            raise KeyError(name)
        return default

    def register_event_handler(self, name, cb):
        self.handlers.setdefault(name, []).append(cb)

    def send_event(self, name, *args):
        self.events.append(name)
        for cb in self.handlers.get(name, []):
            cb(*args)


class Config:
    error = CommandError

    def __init__(self, printer, values=None):
        self.printer = printer
        self.values = values or {}

    def get_printer(self):
        return self.printer

    def get_name(self):
        return 'qidi_home'

    def get(self, key, default=None):
        return self.values.get(key, default)

    def getboolean(self, key, default=None):
        return self.values.get(key, default)

    def getint(self, key, default=None, minval=None, maxval=None):
        return self.values.get(key, default)

    def getfloat(self, key, default=None, minval=None, maxval=None,
                 above=None):
        return self.values.get(key, default)


sys.modules['homing'] = FakeHomingModule
import qidi_home as H

H.TRACE_DIR = os.path.join(HERE, '__pycache__', 'home_traces')


def build(values=None, variables=None, seed=1):
    p = Printer(variables, seed)
    FakeHomingModule.printer = p
    q = H.QidiHome(Config(p, values))
    p.qidi = q
    for cb in p.handlers.get('klippy:ready', []):
        cb()
    return p, q


LEVEL = 60.                     # of the two drivers' errors added


def onset_coord(p, axis):
    """The coordinate the toolhead now gives where the end's spring starts."""
    return p.sim.onset(axis) - p.sim.frame[axis]


def level_coord(p, axis):
    """Where the summed push reaches LEVEL counts, as the toolhead now names
    it (both drivers see the same end, scaled by how much each feels)."""
    d = 1. if axis == 0 else -1.
    g = p.sim.spring[axis]
    feel = p.sim.gain['x'] + p.sim.gain['y']
    if p.sim.creep[axis] is not None:
        k, length = p.sim.creep[axis]
        comp = (LEVEL / feel - k * length) / (g + k)
    else:
        comp = LEVEL / feel / g
    return onset_coord(p, axis) + d * comp


def vs_vo(axis):
    """Level point relative to Valve Oil's home (its halt)."""
    d = 1. if axis == 0 else -1.
    return d * (LEVEL / 2. / G[axis] - DEPTH[axis])


def attempt(fn):
    try:
        fn()
        return None
    except CommandError as e:
        return str(e)


def main():
    ok = True

    print("== bus frames ==")
    ok &= check('query frame FA 01 39 sum', H.query_frame(1)
                == bytes([0xfa, 1, 0x39, (0xfa + 1 + 0x39) & 0xff]))
    ok &= check('reply parsed, signed', H.parse_reply(reply_bytes(3, -1234))
                == (3, -1234))
    bad = bytearray(reply_bytes(3, 5))
    bad[-1] ^= 1
    ok &= check('bad checksum rejected', H.parse_reply(bad) is None)

    print("== the hinge fit ==")
    rng = random.Random(3)
    rows = []
    for i in range(200):
        u = 0.02 * i
        for m, g in (('x', 85.), ('y', 125.)):
            rows.append((u, m, g * max(0., u - 2.5) + rng.gauss(0, 4)))
    u0, slopes, resid = H.hinge_fit(rows)
    ok &= check('finds a soft contact from noisy reads to 10 um',
                abs(u0 - 2.5) < 0.010, '%.4f' % u0)
    ok &= check('and each driver\'s own slope',
                abs(slopes['x'] - 85) < 6 and abs(slopes['y'] - 125) < 6,
                str(slopes))

    print("== one tap, end to end ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')        # Valve Oil + taps, so a known frame
    for axis in (0, 1):
        p.wakes = 0
        res = q.tap(axis, CommandError, keep=True)
        ok &= check('%s: the sampler wakes about once per reply, not every'
                    ' millisecond' % 'XY'[axis],
                    p.wakes <= 1.3 * res['reads'] + 40,
                    '%d wakes for %d reads' % (p.wakes, res['reads']))
        d = 1. if axis == 0 else -1.
        want = level_coord(p, axis)
        ok &= check('%s: contact within 50 um (~2 sigma) of the 60-count'
                    ' point' % 'XY'[axis], abs(res['contact'] - want) < 0.05,
                    '%.4f vs %.4f' % (res['contact'], want))
        mmpc = 39. / 51200
        ok &= check('%s: stopped by contact, both drivers voted, slopes'
                    ' as built' % 'XY'[axis], res['stopped'] == 'contact'
                    # the window takes in a little flat before a steep
                    # end, so slopes read low - the same way every tap
                    and abs(res['slope_sum'] / (2 * G[axis] * mmpc) - 1)
                    < 0.3
                    and abs(res['slopes']['x'] / (G[axis] * mmpc) - 1) < 0.3
                    and abs(res['slopes']['y'] / (G[axis] * mmpc) - 1) < 0.3,
                    '%s %s' % (res['stopped'], res['slopes']))
        ok &= check('%s: push stayed well under half a cycle'
                    % 'XY'[axis], p.sim.peaks[-1] < 150,
                    str(p.sim.peaks[-1]))
        ok &= check('%s: no cycle lost' % 'XY'[axis],
                    not p.sim.slipped and not res['slips'])
        ok &= check('%s: backed off afterwards' % 'XY'[axis],
                    abs(p.sim.pos[axis] - (p.toolhead.kin.rails[axis].info
                                           .position_endstop
                                           - d * q.approach)) < 1e-9)

    print("== an X end that creeps before it climbs ==")
    p, q = build()
    p.sim.creep[0] = (15., 1.0)
    p.gcode.dispatch('G28 X Y')
    errs = []
    for _ in range(4):
        res = q.tap(0, CommandError)
        errs.append(res['contact'] - level_coord(p, 0))
    ok &= check('taps through a creeping pre-load land on the 40-count'
                ' point within 50 um (~2 sigma)',
                max(abs(e) for e in errs) < 0.050,
                str(['%.4f' % e for e in errs]))

    print("== a normal G28 X Y ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')
    ok &= check('3 taps per axis at 2 mm/s, Y again after X',
                p.sim.speeds == [2.] * 9, str(p.sim.speeds))
    for axis in (0, 1):
        pe = p.toolhead.kin.rails[axis].info.position_endstop
        got = level_coord(p, axis)
        ok &= check('%s: position_endstop = the 40-count point'
                    % 'XY'[axis], abs(got - pe) < 0.025,
                    '%.4f vs %.4f' % (got, pe))
    ok &= check('vs Valve Oil as the springs predict',
                abs(q.last['x']['vs_vo'] - vs_vo(0)) < 0.05
                and abs(q.last['y']['vs_vo'] - vs_vo(1)) < 0.05,
                '%s %s vs %.3f %.3f' % (q.last['x']['vs_vo'],
                                        q.last['y']['vs_vo'], vs_vo(0),
                                        vs_vo(1)))
    ok &= check('monitor told homing began and ended, per tap set',
                p.events.count('homing:home_rails_begin') == 3
                and p.events.count('homing:home_rails_end') == 3)

    p, q = build({'offset_x': vs_vo(0), 'offset_y': vs_vo(1)})
    p.gcode.dispatch('G28 X Y')
    for axis in (0, 1):
        pe = p.toolhead.kin.rails[axis].info.position_endstop
        halt = ONSET[axis] + (1. if axis == 0 else -1.) * DEPTH[axis]
        ok &= check('%s: offset keeps Valve Oil\'s origin' % 'XY'[axis],
                    abs((halt - p.sim.frame[axis]) - pe) < 0.025,
                    '%.4f vs %.4f' % (halt - p.sim.frame[axis], pe))

    print("== Valve Oil's X touch costs the Y driver a cycle ==")
    p, q = build()
    p.sim.x_touch_loss = True
    p.gcode.dispatch('G28 X Y')
    pe = p.toolhead.kin.rails[1].info.position_endstop
    ok &= check('Y is tapped again after X, so Y is right anyway',
                abs(level_coord(p, 1) - pe) < 0.025,
                '%.4f vs %.4f' % (level_coord(p, 1), pe))
    ok &= check('and the re-tap moved Y by the lost cycle (0.78 mm)',
                abs(abs(q.last['y']['retap_shift']) - 0.78) < 0.05,
                str(q.last['y'].get('retap_shift')))
    g = p.gcode.dispatch('QIDI_HOME_TEST COUNT=3')
    out = '\n'.join(g.responses)
    by_carriage = [float(x) for line in g.responses
                   if 'frame moved X ' in line
                   for x in line.split('frame moved X ')[1].split(' (')[0]
                   .split(' Y ')]
    by_steps = [float(x) for line in g.responses
                if 'steps alone X ' in line
                for x in line.split('steps alone X ')[1].rstrip(')')
                .split(' Y ')]
    ok &= check('repeatability follows the carriage, not the steps: homes'
                ' agree to 60 um', by_carriage
                and max(abs(m) for m in by_carriage) < 0.060, out)
    ok &= check('while the steps alone show the lost cycle',
                by_steps and max(abs(m) for m in by_steps) > 0.5,
                str(by_steps))

    p, q = build()
    p.gcode.dispatch('G28 X')
    ok &= check('an X-only home doesn\'t drive Y to its end',
                p.sim.speeds == [2.] * 3, str(p.sim.speeds))

    print("== repeatability ==")
    p, q = build(seed=7)
    p.gcode.dispatch('G28 X Y')
    g = p.gcode.dispatch('QIDI_HOME_TEST COUNT=4')
    out = '\n'.join(g.responses)
    ok &= check('QIDI_HOME_TEST reports repeatability and the offset to'
                ' keep the origin', 'home-to-home' in out
                and 'offset_x' in out, out)
    moved = [float(x) for line in g.responses if 'frame moved X ' in line
             for x in line.split('frame moved X ')[1].split(' (')[0]
             .split(' Y ')]
    ok &= check('with 4 counts of noise, homes agree to 60 um',
                moved and max(abs(m) for m in moved) < 0.060, str(moved))

    print("== taps-only repeatability ==")
    p, q = build(seed=11)
    p.sim.x_touch_loss = True
    p.gcode.dispatch('G28 X Y')
    n = len(p.sim.speeds)
    g = p.gcode.dispatch('QIDI_HOME_TEST MODE=TAPS COUNT=4')
    out = '\n'.join(g.responses)
    moved = [float(x) for line in g.responses if 'frame moved X ' in line
             for x in line.split('frame moved X ')[1].split(' Y ')]
    ok &= check('MODE=TAPS runs X then Y tap sets, no G28 between',
                p.sim.speeds[n:] == [2.] * 24, str(len(p.sim.speeds) - n))
    ok &= check('and its passes agree to 60 um (motors on: steps are'
                ' valid)', len(moved) == 8
                and max(abs(m) for m in moved) < 0.060, out)
    ok &= check('the summary gives sd and worst per axis',
                'frame moved sd' in out and '0 failed' in out, out)
    p, q = build()
    p.toolhead.homed = 'z'
    err = attempt(lambda: p.gcode.dispatch('QIDI_HOME_TEST MODE=TAPS'))
    ok &= check('MODE=TAPS refuses until X and Y are homed',
                err is not None and 'home X and Y' in err, str(err))

    print("== every tap from the same place ==")
    p, q = build(seed=5)
    p.sim.cross[1] = 0.01            # Y's end moves 0.2 mm per 20 mm of X
    p.sim.pos[0] = 365.              # where the last G28 left X, as on the
                                     # machine (Valve Oil's -20 back-off)
    p.sim.cross[0] = 0.005
    p.gcode.dispatch('G28 X Y')
    g28 = p.sim.taps_from[3:]        # X taps and the Y re-tap
    ok &= check('G28: X tapped from Y 33, Y re-tapped from X 388',
                set(g28) == {(0, 33.0), (1, 388.0)}, str(g28))
    p.sim.pos[0] = 300.              # leave X and Y somewhere else
    p.sim.pos[1] = 150.
    n = len(p.sim.taps_from)
    g = p.gcode.dispatch('QIDI_HOME_TEST MODE=TAPS COUNT=3')
    taps = p.sim.taps_from[n:]
    ok &= check('MODE=TAPS taps from exactly the same places',
                set(taps) == {(0, 33.0), (1, 388.0)}, str(set(taps)))
    moved = [float(x) for line in g.responses if 'frame moved X ' in line
             for x in line.split('frame moved X ')[1].split(' Y ')]
    ok &= check('so ends that move with the other axis don\'t show up as'
                ' scatter (passes within 60 um)', len(moved) == 6
                and max(abs(m) for m in moved) < 0.060, str(moved))
    p.sim.pos[0] = 300.
    n = len(p.sim.taps_from)
    p.gcode.dispatch('QIDI_HOME_PROBE AXIS=Y')
    ok &= check('the probe taps from there too',
                p.sim.taps_from[n:] == [(1, 388.0)],
                str(p.sim.taps_from[n:]))
    p, q = build()
    p.sim.pos[0] = 250.
    p.gcode.dispatch('G28 X Y')
    ok &= check('a G28\'s first Y taps never drive X (its frame is made'
                ' up then)', p.sim.taps_from[0] == (1, 250.0),
                str(p.sim.taps_from[:1]))

    print("== outer call and switch ==")
    p, q = build(variables={'qidi_home': 0})
    p.gcode.dispatch('G28 X Y')
    ok &= check('switched off by saved variable -> no taps',
                p.sim.speeds == [])
    p, q = build()
    p.gcode.dispatch('G28.6245197 X')
    ok &= check('outer + inner call tap once, not twice',
                p.sim.speeds == [2.] * 3, str(p.sim.speeds))

    print("== failures ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')
    p.sim.spring[0] = 0.
    err = attempt(lambda: q.tap(0, CommandError))
    ok &= check('no rise within the margin -> refused, not guessed',
                err is not None and 'without' in err, str(err))
    ok &= check('and backed off afterwards', abs(p.sim.pos[0] - 388.) < 1e-9,
                str(p.sim.pos[0]))

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    p.sim.silent = True
    err = attempt(lambda: q.tap(1, CommandError))
    ok &= check('drivers silent -> the tap stops itself and fails',
                err is not None and ('silent' in err or 'steady' in err),
                str(err))
    ok &= check('silent tap halted early, not at the end', p.sim.halted)

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    p.sim.force_slip = 'x'
    err = attempt(lambda: q.tap(1, CommandError))
    ok &= check('a driver that loses a cycle fails the tap, by name',
                err is not None and 'X driver slipped' in err, str(err))

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    orig_tap = q.tap

    def blocked(axis, error, *a, **k):
        # something 1.6 mm short of the end, after Valve Oil's find
        p.sim.wall_shift[axis] = -1.6 if axis == 0 else 1.6
        try:
            return orig_tap(axis, error, *a, **k)
        finally:
            p.sim.wall_shift[axis] = 0.
    q.tap = blocked
    err = attempt(lambda: p.gcode.dispatch('G28 X'))
    ok &= check('an obstacle before the end is refused',
                err is not None and ('early' in err or 'way' in err
                                     or 'steady' in err), str(err))
    ok &= check('and it was pushed well under half a cycle',
                max(p.sim.peaks[-3:]) < 300, str(p.sim.peaks[-3:]))
    ok &= check('without losing a cycle', not p.sim.slipped,
                str(p.sim.slipped))

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    p.sim.gain['x'] = 0.
    res = q.tap(0, CommandError)
    ok &= check('a driver that feels nothing doesn\'t vote, the other fits',
                abs(res['slopes']['x']) < 0.01
                # half the signal: within 80 um, ~3 sigma
                and abs(res['contact'] - level_coord(p, 0)) < 0.08,
                '%s %.4f vs %.4f' % (res['slopes'],
                                     res['contact'], level_coord(p, 0)))
    p.sim.gain['y'] = 0.
    err = attempt(lambda: q.tap(0, CommandError))
    ok &= check('neither driver feeling it is still refused',
                err is not None, str(err))

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    orig_t = q.tap
    calls = {'n': 0}

    def one_slip(axis, error, *a, **k):
        calls['n'] += 1
        if calls['n'] == 4:
            p.sim.force_slip = 'x'
        return orig_t(axis, error, *a, **k)
    q.tap = one_slip
    g = p.gcode.dispatch('QIDI_HOME_TEST COUNT=3')
    out = '\n'.join(g.responses)
    ok &= check('QIDI_HOME_TEST counts a failed home and carries on',
                '1 failed' in out and 'home 3/3:' in out
                and 'FAILED' in out, out)

    p, q = build()
    p.gcode.dispatch('G28 X Y')
    shifts = iter([0., 0., 0.2, 0., 0.2, 0., 0.2] + [0.] * 10)
    orig = q.tap

    def jittery(axis, error, *a, **k):
        p.sim.wall_shift[axis] = next(shifts)
        return orig(axis, error, *a, **k)
    q.tap = jittery
    err = attempt(lambda: p.gcode.dispatch('G28 X'))
    ok &= check('taps that keep disagreeing fail the home after retries',
                err is not None and 'disagreed' in err, str(err))
    ok &= check('home_rails_end still sent after the failure',
                p.events[-1] == 'homing:home_rails_end')

    print("== frame bookkeeping ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')
    snap = q._snapshot()
    p.sim.frame[0] += 5.0           # the carriage slipped 5 mm in X
    p.sim.frame[1] -= 2.0
    p.gcode.dispatch('G28 X Y')
    dx, dy = q._frame_change(snap)
    ok &= check('frame change after a slip is measured',
                abs(dx - 5.0) < 0.08 and abs(dy + 2.0) < 0.08,
                '%.4f %.4f' % (dx, dy))

    print("== probe command ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')
    n_events = len(p.events)
    g = p.gcode.dispatch('QIDI_HOME_PROBE AXIS=Y')
    out = '\n'.join(g.responses)
    ok &= check('QIDI_HOME_PROBE reports contact, slopes, noise, resting'
                ' errors, saves a trace', 'contact' in out
                and 'slopes' in out and 'noise' in out and 'resting' in out
                and 'trace:' in out, out)
    ok &= check('and pauses Valve Oil\'s monitor around the tap',
                p.events[n_events:] == ['homing:home_rails_begin',
                                        'homing:home_rails_end'],
                str(p.events[n_events:]))

    print("== recovery ==")
    p, q = build()
    p.gcode.dispatch('G28 X Y')
    p.objects['print_stats'] = Obj({'state': 'printing'})
    p.objects['print_stats'].print_start_time = 100.
    p.gcode.lines = []
    p.sim.frame[0] += 3.0
    p.monitor.slipped = {'x': 15, 'y': -10}     # as on 2026-12-01 12:56
    g = p.gcode.dispatch('_VO_STEP_LOSS_RECOVER')
    lines = p.gcode.lines
    order = ['SAVE_GCODE_STATE NAME=qidi_slip_recover', 'G1 E-0.800 F1800',
             'G1 Z2.000 F600', 'G28 X Y', 'OPTIMIZED_MOVE_TO_TRASH',
             'M109 S250.0', 'G1 E2.300 F300', 'VO_WIPE_NOZZLE_DROP',
             '_VO_LEAVE_CHUTE', 'G1 X120.000 Y130.000 F6000',
             'RESTORE_GCODE_STATE NAME=qidi_slip_recover MOVE=1'
             ' MOVE_SPEED=10']
    idx = [lines.index(o) if o in lines else -1 for o in order]
    ok &= check('recovery runs in order: save, retract, hop, home, chute,'
                ' heat, prime, wipe, leave, return, restore',
                -1 not in idx and idx == sorted(idx), str(idx))
    ok &= check('Valve Oil in-place correction never called',
                'VO_STEP_LOSS_CORRECT' not in lines)
    ok &= check('the slip is reported as Valve Oil measured it (X 1.95,'
                ' Y 9.75 mm, as its own correction said that day)',
                abs(abs(q.last_recovery['x']) - 1.95) < 0.01
                and abs(abs(q.last_recovery['y']) - 9.75) < 0.01
                and any('1.95 mm in X and 9.75 mm in Y' in r
                        for r in g.responses), str(g.responses))
    p.monitor.slipped = {}
    g = p.gcode.dispatch('QIDI_SLIP_RECOVER TEST=1')
    ok &= check('a test run says no slip was reported, not a made-up size',
                any('no slip had been reported' in r for r in g.responses),
                str(g.responses))
    ok &= check('monitor allowed another recovery (1 of 3 used)',
                p.monitor.recoveries == 0)
    p.monitor.recoveries = 1
    p.gcode.dispatch('_VO_STEP_LOSS_RECOVER')
    p.monitor.recoveries = 1
    p.gcode.dispatch('_VO_STEP_LOSS_RECOVER')
    ok &= check('after max_recoveries the monitor is left to pause',
                p.monitor.recoveries == 1 and q.recoveries == 3)

    p, q = build()
    err = attempt(lambda: p.gcode.dispatch('QIDI_SLIP_RECOVER'))
    ok &= check('QIDI_SLIP_RECOVER refuses with no print unless TEST=1',
                err is not None and 'TEST=1' in err, str(err))

    print("== only on Valve Oil ==")
    p = Printer(None, 1)
    p.gcode.register_command('_VO_PREP_XY_HOME', None)
    FakeHomingModule.printer = p
    q = H.QidiHome(Config(p, None))
    p.qidi = q
    for cb in p.handlers.get('klippy:ready', []):
        cb()
    ok &= check('without Valve Oil\'s homing the taps hook nothing',
                not q.hooked and p.gcode.ready_gcode_handlers.get(
                    'G28.6245197') == p.override.cmd_G28)

    print("== config ==")
    for values, word in (({'approach': 2.5}, 'approach'),
                         ({'current': 'max'}, 'current')):
        err = attempt(lambda: build(values))
        ok &= check('rejects %s' % word, err is not None and word in err,
                    str(err))

    print('\nALL PASS' if ok else '\nFAILURES')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
