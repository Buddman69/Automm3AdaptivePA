"""Off-printer tests for qidi_step_queue.py."""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import qidi_step_queue as S


def check(label, cond, detail=''):
    print(("  PASS  " if cond else "  FAIL  ") + label + (
        ('  <- ' + detail) if detail and not cond else ''))
    return cond


class Gcode:
    def __init__(self):
        self.cmds = {}

    def register_command(self, name, func, desc=None):
        self.cmds[name] = func


class GCmd:
    def __init__(self):
        self.out = []

    def respond_info(self, msg):
        self.out.append(msg)


class Printer:
    def __init__(self, objects):
        self.objects = objects
        self.handlers = {}

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)


class Config:
    def __init__(self, printer, values=None):
        self.printer = printer
        self.values = values or {}

    def get_printer(self):
        return self.printer

    def getfloat(self, key, default=None, minval=None, maxval=None,
                 above=None):
        v = self.values.get(key, default)
        if (minval is not None and v < minval) or \
                (maxval is not None and v > maxval) or \
                (above is not None and v <= above):
            raise ValueError("bad %s" % key)
        return v


def fake_klipper_014():
    """A motion_queuing module as Klipper 0.14 has it, registered in
    sys.modules the way klippy imports extras."""
    mod = types.ModuleType('extras.motion_queuing')
    mod.BGFLUSH_SG_LOW_TIME = 0.450
    mod.BGFLUSH_SG_HIGH_TIME = 0.700

    class PrinterMotionQueuing:
        pass
    PrinterMotionQueuing.__module__ = mod.__name__
    mod.PrinterMotionQueuing = PrinterMotionQueuing
    sys.modules[mod.__name__] = mod
    return mod, PrinterMotionQueuing()


def build(objects, values=None):
    g = Gcode()
    objects = dict(objects, gcode=g)
    p = Printer(objects)
    q = S.load_config(Config(p, values))
    for cb in p.handlers.get('klippy:connect', []):
        cb()
    return p, g, q


def main():
    ok = True
    print("== on Klipper 0.14 (Valve Oil's) ==")
    mod, mq = fake_klipper_014()
    p, g, q = build({'motion_queuing': mq})
    ok &= check('window set to 1.25-1.5 s',
                mod.BGFLUSH_SG_LOW_TIME == 1.25
                and mod.BGFLUSH_SG_HIGH_TIME == 1.5)
    ok &= check('the original is remembered', q.applied == (0.45, 0.70),
                str(q.applied))
    c = GCmd()
    g.cmds['QIDI_STEP_QUEUE'](c)
    ok &= check('QIDI_STEP_QUEUE reports it',
                '1.25-1.50' in c.out[0] and '0.45-0.70' in c.out[0], c.out[0])

    mod, mq = fake_klipper_014()
    build({'motion_queuing': mq}, {'low': 1.75, 'high': 2.0})
    ok &= check('low/high from config', mod.BGFLUSH_SG_LOW_TIME == 1.75
                and mod.BGFLUSH_SG_HIGH_TIME == 2.0)

    for values, word in (({'low': 0.3}, 'below Klipper'),
                         ({'low': 1.5, 'high': 1.5}, 'high not above low')):
        mod, mq = fake_klipper_014()
        try:
            build({'motion_queuing': mq}, values)
            err = None
        except ValueError as e:
            err = e
        ok &= check('rejects %s' % word, err is not None
                    and mod.BGFLUSH_SG_LOW_TIME == 0.45)

    print("== on Valve Oil 26.11.30.1+ (already 1.95-2.20 s) ==")
    mod, mq = fake_klipper_014()
    mod.BGFLUSH_SG_LOW_TIME, mod.BGFLUSH_SG_HIGH_TIME = 1.95, 2.20
    p, g, q = build({'motion_queuing': mq})
    ok &= check('never shortened', mod.BGFLUSH_SG_LOW_TIME == 1.95
                and mod.BGFLUSH_SG_HIGH_TIME == 2.20,
                '%s-%s' % (mod.BGFLUSH_SG_LOW_TIME, mod.BGFLUSH_SG_HIGH_TIME))
    ok &= check('reported as not applied', q.applied is None
                and 'left as it is' in q.status, q.status)
    mod, mq = fake_klipper_014()
    mod.BGFLUSH_SG_LOW_TIME, mod.BGFLUSH_SG_HIGH_TIME = 1.0, 1.2
    build({'motion_queuing': mq})
    ok &= check('each limit raised only as far as needed',
                mod.BGFLUSH_SG_LOW_TIME == 1.25
                and mod.BGFLUSH_SG_HIGH_TIME == 1.5)

    print("== on QIDI's Klipper (no motion_queuing) ==")
    p, g, q = build({})
    c = GCmd()
    g.cmds['QIDI_STEP_QUEUE'](c)
    ok &= check('does nothing, and says so', q.applied is None
                and 'nothing changed' in c.out[0], c.out[0])

    print('\nALL PASS' if ok else '\nFAILURES')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
