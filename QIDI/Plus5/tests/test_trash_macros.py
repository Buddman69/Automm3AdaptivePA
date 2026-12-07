"""Off-printer tests for the chute-macro resolve in the five modules that use it.

Valve Oil renamed OPTIMIZED_* -> VO_* in 26.11.22 and Klipper carries on past
an unknown command, so each module must pick the chute macro the printer has,
and refuse before heating when it has none. Checked on the resolve itself and
on where each module calls it: first statement of every heating command.
"""
import inspect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from test_flow_ramp import check
import qidi_flow_ramp
import qidi_flow_bed_search
import qidi_pa_measure
import qidi_pa_bed_measure
import qidi_auto_cal_bed

MODULES = {
    qidi_flow_ramp: ['_run_RAMP', '_run_WIPE', '_run_SEARCH'],
    qidi_flow_bed_search: ['_run_RAMP', '_run_WIPE', '_run_SEARCH'],
    qidi_pa_measure: ['_run'],
    qidi_pa_bed_measure: ['_run'],
    qidi_auto_cal_bed: ['_run_PREPARE'],
}


class GCmd:
    def error(self, msg):
        return RuntimeError(msg)


class Dispatcher:
    def __init__(self, names):
        self.ready_gcode_handlers = dict.fromkeys(names)


def owner(mod):
    for _, cls in inspect.getmembers(mod, inspect.isclass):
        if cls.__module__ == mod.__name__ and hasattr(cls, '_resolve_trash'):
            return cls


def resolve(cls, names):
    obj = cls.__new__(cls)
    obj.gcode = Dispatcher(names)
    obj.trash_macro = None
    try:
        obj._resolve_trash(GCmd())
        return obj.trash_macro, None
    except RuntimeError as e:
        return obj.trash_macro, str(e)


def main():
    ok = True
    for mod, funcs in MODULES.items():
        name = mod.__name__
        print(name)
        cls = owner(mod)
        ok &= check('has _resolve_trash', cls is not None)
        if cls is None:
            continue
        got, err = resolve(cls, ['OPTIMIZED_MOVE_TO_TRASH', 'G28'])
        ok &= check('current name used', got == 'OPTIMIZED_MOVE_TO_TRASH'
                    and err is None, '%s %s' % (got, err))
        got, err = resolve(cls, ['VO_MOVE_TO_TRASH'])
        ok &= check('a VO_ rename still resolves',
                    got == 'VO_MOVE_TO_TRASH' and err is None,
                    '%s %s' % (got, err))
        got, err = resolve(cls, ['MOVE_TO_TRASH', 'G28'])
        ok &= check('stock QIDI firmware resolves to MOVE_TO_TRASH',
                    got == 'MOVE_TO_TRASH' and err is None,
                    '%s %s' % (got, err))
        got, err = resolve(cls, ['MOVE_TO_TRASH', 'VO_MOVE_TO_TRASH'])
        ok &= check("Valve Oil's macro preferred over QIDI's",
                    got == 'VO_MOVE_TO_TRASH' and err is None,
                    '%s %s' % (got, err))
        got, err = resolve(cls, ['G28'])
        ok &= check('no chute macro -> refused, naming all three',
                    err is not None and 'OPTIMIZED_MOVE_TO_TRASH' in err
                    and 'VO_MOVE_TO_TRASH' in err
                    and ', MOVE_TO_TRASH' in err, str(err))
        src = inspect.getsource(mod)
        ok &= check('no hard-coded chute macro left',
                    '"OPTIMIZED_MOVE_TO_TRASH"' not in src)
        for fn in funcs:
            body = inspect.getsource(getattr(cls, fn)).split('\n')
            first = next(l.strip() for l in body[1:] if l.strip()
                         and not l.strip().startswith(('#', '"""')))
            ok &= check('%s resolves first' % fn,
                        first == 'self._resolve_trash(gcmd)', first)
    print('\nALL PASS' if ok else '\nFAILURES')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
