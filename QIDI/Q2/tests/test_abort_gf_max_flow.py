"""Off-printer tests for the abort_gf and max_flow options and QMAX= on the
orchestrators.

abort_gf: the force abort in Stage 1 and Stage 3 was the module constant
ABORT_GF (1650 gf), chosen for the stock cell's ~2000 gf rating. A hotend
with its own strain gauge (e.g. the Phaetus Conch on a Q2) needs another one.

variance_gf / settled_slope_gf_s: Stage 1's slip (within-step sd) and
equilibrium (drift) limits, which were the constants DEFAULT_VARIANCE_GF and
SETTLED_SLOPE_GF_S.

max_flow: the hotend's rated flow. Stage 1 never searches above it and takes
it as the limit when nothing fails below it; QIDI_PA_ENVELOPE and the
orchestrators' QMAX= refuse anything above it.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from mock_klipper import MockReactor, MockPrinter, MockConfig
from test_flow_ramp import (ScriptGCode, MockToolhead, MockExtruder,
                            MockHeaters, check)
from test_flow_search import OracleSensor, limit_from, working_from, tested
import qidi_flow_ramp as FR
import qidi_flow_bed_search as FB
import qidi_pa_measure as PA
import qidi_pa_bed_measure as PB
import qidi_pa_envelope as EN
import qidi_auto_cal as AC
import qidi_auto_cal_bed as ACB


class SteadySensor(OracleSensor):
    """Every flow equilibrates at the same force, `gf`."""

    def __init__(self, gf):
        OracleSensor.__init__(self, 999.0)
        self.gf = gf

    def read_origin_data(self):
        self.reads += 1
        gf = self.gf if self.q > 0 else 0.0      # nothing while taring
        return int(self.tare + gf * self.cpg)


class NoisySensor(SteadySensor):
    """Steady at `gf`, alternating +/- `noise` gf: within-step sd ~ noise."""

    def __init__(self, gf, noise):
        SteadySensor.__init__(self, gf)
        self.noise = noise
        self.n = 0

    def read_origin_data(self):
        self.reads += 1
        if self.q <= 0:
            return int(self.tare)
        self.n += 1
        gf = self.gf + (self.noise if self.n % 2 else -self.noise)
        return int(self.tare + gf * self.cpg)


class DriftSensor(SteadySensor):
    """Climbs `rate` gf/s for ever at every flow (30 reads a second)."""

    def __init__(self, gf, rate):
        SteadySensor.__init__(self, gf)
        self.rate = rate

    def read_origin_data(self):
        self.reads += 1
        if self.q <= 0:
            return int(self.tare)
        self.t += 1
        return int(self.tare + (self.gf + self.rate * self.t / 30.0)
                   * self.cpg)


def build(tmpdir, sensor, **cfg):
    printer = MockPrinter(MockReactor())
    g = ScriptGCode()
    printer._objects['gcode'] = g

    class Root:
        pass
    r = Root(); r.sensor_helper = sensor
    printer.add('probe_air', r)
    printer.add('toolhead', MockToolhead('xyz'))
    printer.add('extruder', MockExtruder())
    printer.add('heaters', MockHeaters())
    v = {'out_dir': tmpdir}
    v.update(cfg)
    mod = FR.load_config(MockConfig(printer, v))
    return g, mod, printer


def run_search(tmpdir, sensor, cfg, **kw):
    g, mod, p = build(tmpdir, sensor, **cfg)
    sensor.cpg = mod.counts_per_gf
    orig = FR.QidiFlowRamp._run_step

    def patched(self, gcmd, read, toolhead, idx, q, hz, tare, abort_counts,
                var_abort, **kwargs):
        sensor.q, sensor.t = q, 0
        r = orig(self, gcmd, read, toolhead, idx, q, hz, tare, abort_counts,
                 var_abort, **kwargs)
        sensor.q, sensor.t = 0.0, 0
        return r
    FR.QidiFlowRamp._run_step = patched
    try:
        params = dict(HZ=30, MAX_E=9000)
        params.update(kw)
        try:
            out = g.run('QIDI_FLOW_SEARCH', **params)
        except Exception as e:
            out = g.output + ["ERROR: %s" % (e,)]
    finally:
        FR.QidiFlowRamp._run_step = orig
    return out


def load(module, printer, **cfg):
    return module.load_config(MockConfig(printer, cfg))


def printer_with_gcode():
    printer = MockPrinter(MockReactor())
    g = ScriptGCode()
    printer._objects['gcode'] = g
    return printer, g


class FakeRaw:
    """Ramps to `counts` in steps under the torn-sample gate, as melt
    pressure does, then holds."""

    def __init__(self, start, counts, step=20000):
        self.v, self.counts, self.step = start, counts, step

    def send(self, args):
        if self.v != self.counts:
            d = self.counts - self.v
            self.v += max(-self.step, min(self.step, d))
        u = self.v & 0xFFFFFF
        return {'data': bytes([u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF])}


class FakeMcu:
    def __init__(self, reactor):
        self.reactor = reactor
        self.n = 0

    def estimated_print_time(self, host):
        self.n += 1
        return self.n * 0.01


class Gcmd:
    def error(self, m):
        return RuntimeError(m)


def stage3_collect(module, force_gf, **cfg):
    """Run Stage 3's sampling loop once at a steady force; return the error
    text, or None if it collected without aborting."""
    printer, g = printer_with_gcode()
    tmp = tempfile.mkdtemp()
    mod = load(module, printer, out_dir=tmp, **cfg)
    tare = 1000
    raw = FakeRaw(tare, int(tare - force_gf * mod.counts_per_gf))   # melt is negative
    try:
        mod._collect(Gcmd(), raw, 1, FakeMcu(mod.reactor), 0.5, tare, 1e9)
    except RuntimeError as e:
        return str(e)
    return None


def main():
    ok = True
    tmp = tempfile.mkdtemp()

    print("\n== abort_gf: defaults unchanged ==")
    for M in (FR, FB):
        printer, _ = printer_with_gcode()
        m = load(M, printer, out_dir=tmp)
        ok &= check("%s: abort_gf defaults to ABORT_GF" % M.__name__,
                    m.abort_gf == M.ABORT_GF, str(m.abort_gf))
        ok &= check("%s: max_flow defaults to SEARCH_MAX_Q" % M.__name__,
                    m.max_flow == M.SEARCH_MAX_Q, str(m.max_flow))
        ok &= check("%s: default abort counts unchanged" % M.__name__,
                    M._default_abort_counts(201.0) == int(1650.0 * 201.0))
        ok &= check("%s: abort counts follow abort_gf" % M.__name__,
                    M._default_abort_counts(85.0, 5000.0) == int(5000.0 * 85.0))

    print("\n== abort_gf: Stage 1 honours it ==")
    out = run_search(tmp, SteadySensor(2000.0), {'counts_per_gf': 85.0})
    text = "\n".join(out)
    ok &= check("a steady 2000 gf fails at the stock 1650 gf",
                'BELOW the coarse floor' in text and limit_from(out) is None,
                text[-300:])
    out = run_search(tmp, SteadySensor(2000.0),
                     {'counts_per_gf': 85.0, 'abort_gf': 5000.0}, MAXQ=25)
    text = "\n".join(out)
    ok &= check("and passes with abort_gf 5000",
                'BELOW the coarse floor' not in text and 'over the' not in text,
                text[-300:])

    print("\n== abort_gf: Stage 3 honours it, chute and bed ==")
    for M in (PA, PB):
        e = stage3_collect(M, 2000.0, counts_per_gf=85.0)
        ok &= check("%s: 2000 gf aborts at the stock limit" % M.__name__,
                    e is not None and 'FORCE ABORT' in e and '1650' in e, str(e))
        e = stage3_collect(M, 2000.0, counts_per_gf=85.0, abort_gf=5000.0)
        ok &= check("%s: and collects with abort_gf 5000" % M.__name__,
                    e is None, str(e))
        e = stage3_collect(M, 5200.0, counts_per_gf=85.0, abort_gf=5000.0)
        ok &= check("%s: 5200 gf still aborts at 5000" % M.__name__,
                    e is not None and '5000' in e, str(e))

    print("\n== max_flow: the search never goes above it ==")
    cfg = {'counts_per_gf': 85.0, 'abort_gf': 5000.0, 'max_flow': 30.0}
    out = run_search(tmp, OracleSensor(999.0), cfg)
    text = "\n".join(out)
    qs = tested(out)
    ok &= check("nothing above 30 is commanded", max(qs) <= 30.0 + 1e-9,
                str(sorted(set(qs))))
    ok &= check("30 itself is tested", 30.0 in qs, str(sorted(set(qs))))
    ok &= check("nothing failing below the rating makes 30 the limit",
                limit_from(out) == 30.0 and 'taking it as the limit' in text,
                text[-400:])
    ok &= check("and the working max is 30 x margin",
                working_from(out) == FR._working_max(30.0),
                str(working_from(out)))

    out = run_search(tmp, OracleSensor(22.0), cfg)
    ok &= check("a real limit below the rating is still found (22)",
                limit_from(out) == 22.0, str(limit_from(out)))

    out = run_search(tmp, OracleSensor(999.0), cfg, MAXQ=40)
    ok &= check("MAXQ above max_flow is refused",
                any('maximum of' in l for l in out), out[-1:])

    out = run_search(tmp, OracleSensor(999.0), cfg, MAXQ=20)
    text = "\n".join(out)
    ok &= check("a smaller hand-given MAXQ keeps upstream's meaning",
                'ABOVE the tested range' in text and limit_from(out) is None,
                text[-300:])

    print("\n== the bed copy carries the same changes ==")
    src_fr = open(FR.__file__).read()
    src_fb = open(FB.__file__).read()
    for frag in ("self.abort_gf = config.getfloat('abort_gf', ABORT_GF",
                 "self.max_flow = config.getfloat('max_flow', SEARCH_MAX_Q",
                 "maxq = gcmd.get_float('MAXQ', self.max_flow",
                 "capped = (self.max_flow < SEARCH_MAX_Q",
                 "_default_abort_counts(self.counts_per_gf, self.abort_gf)"):
        ok &= check("both have: %s" % frag[:50],
                    frag in src_fr and frag in src_fb)

    print("\n== max_flow: the envelope refuses QMAX above it ==")
    printer, g = printer_with_gcode()
    env = load(EN, printer, out_dir=tmp, max_flow=30.0)
    try:
        g.run('QIDI_PA_ENVELOPE', QMAX=31)
        err = None
    except Exception as e:
        err = str(e)
    ok &= check("QMAX 31 refused", err is not None and 'max_flow' in err,
                str(err))
    try:
        g.run('QIDI_PA_ENVELOPE', QMAX=30)
        err = None
    except Exception as e:
        err = str(e)
    ok &= check("QMAX 30 accepted", err is None, str(err))
    printer, g = printer_with_gcode()
    env = load(EN, printer, out_dir=tmp)
    ok &= check("unset, max_flow is None (no limit)", env.max_flow is None)

    print("\n== QMAX= on the orchestrators ==")
    for M, cmd in ((AC, 'QIDI_AUTO_CALIBRATE'),
                   (ACB, 'QIDI_AUTO_CALIBRATE_BED')):
        printer, g = printer_with_gcode()
        load(EN, printer, out_dir=tmp, max_flow=30.0)
        printer.add('qidi_pa_envelope',
                    type('E', (), {'max_flow': 30.0})())
        load(M, printer, out_dir=tmp)
        try:
            out = g.run(cmd, DRY=1, QMAX=31, TEMP=250)
            err = None
        except Exception as e:
            err, out = str(e), g.output
        ok &= check("%s QMAX=31 refused before anything runs" % cmd,
                    err is not None and 'max_flow' in err
                    and not getattr(g, 'scripts', []), str(err))
        try:
            out = g.run(cmd, DRY=1, QMAX=23, TEMP=250)
            err = None
        except Exception as e:
            err, out = str(e), g.output
        text = "\n".join(out)
        ok &= check("%s QMAX=23 says Stage 1 is skipped" % cmd,
                    err is None and 'Stage 1 skipped' in text, str(err) + text[:300])
        search = 'QIDI_FLOW_BED_SEARCH' if M is ACB else 'QIDI_FLOW_SEARCH'
        plan = [l for l in out if l.startswith('   ')]
        ok &= check("%s DRY QMAX=23: plan has no %s, envelope gets QMAX"
                    % (cmd, search),
                    not any(search + ' TEMP' in l for l in plan)
                    and any('QIDI_PA_ENVELOPE QMAX=23.000' in l for l in plan),
                    "\n".join(plan))
        nums = [int(l.split()[0]) for l in plan]
        ok &= check("%s DRY QMAX=23: steps numbered without gaps" % cmd,
                    nums == list(range(nums[0], nums[0] + len(nums))),
                    str(nums))
        head = [l for l in out if 'full ' in l and 'calibration at' in l]
        ok &= check("%s QMAX=23: headline doesn't promise a flow search" % cmd,
                    head and 'flow search' not in head[-1], str(head))
        out = g.run(cmd, DRY=1, SKIP_FLOW=1, TEMP=250)
        plan = [l for l in out if l.startswith('   ')]
        ok &= check("%s DRY SKIP_FLOW=1: plan has no %s" % (cmd, search),
                    not any(search + ' TEMP' in l for l in plan)
                    and any('SKIP_FLOW' in l for l in plan), "\n".join(plan))
        out = g.run(cmd, DRY=1, TEMP=250)
        plan = [l for l in out if l.startswith('   ')]
        ok &= check("%s DRY: plan still runs %s by default" % (cmd, search),
                    any(search + ' TEMP=250' in l for l in plan),
                    "\n".join(plan))
        nums = [int(l.split()[0]) for l in plan]
        ok &= check("%s DRY: default steps numbered without gaps" % cmd,
                    nums == list(range(nums[0], nums[0] + len(nums))),
                    str(nums))
        head = [l for l in out if 'full ' in l and 'calibration at' in l]
        ok &= check("%s: default headline names the flow search" % cmd,
                    head and 'flow search, then PA' in head[-1], str(head))

    print("\n== variance_gf / settled_slope_gf_s ==")
    for M in (FR, FB):
        printer, _ = printer_with_gcode()
        m = load(M, printer, out_dir=tmp)
        ok &= check("%s: variance_gf defaults to 35" % M.__name__,
                    m.variance_gf == M.DEFAULT_VARIANCE_GF == 35.0)
        ok &= check("%s: settled_slope_gf_s defaults to 6" % M.__name__,
                    m.settled_slope_gf_s == M.SETTLED_SLOPE_GF_S == 6.0)
    cfg = {'counts_per_gf': 85.0, 'abort_gf': 5000.0}
    out = run_search(tmp, NoisySensor(1000.0, 50.0), cfg, MAXQ=25)
    text = "\n".join(out)
    ok &= check("50 gf of noise fails on variance at the default 35",
                'variance' in text and limit_from(out) is None, text[-300:])
    out = run_search(tmp, NoisySensor(1000.0, 50.0),
                     dict(cfg, variance_gf=70.0), MAXQ=25)
    text = "\n".join(out)
    ok &= check("and passes with variance_gf 70",
                'FAIL' not in text, text[-300:])
    out = run_search(tmp, NoisySensor(1000.0, 50.0),
                     dict(cfg, variance_gf=70.0), MAXQ=25, VARIANCE_ABORT=35)
    text = "\n".join(out)
    ok &= check("VARIANCE_ABORT= still overrides it for one run",
                'variance' in text, text[-300:])
    out = run_search(tmp, DriftSensor(1000.0, 9.0), cfg, MAXQ=25)
    text = "\n".join(out)
    ok &= check("a 9 gf/s drift never settles at the default 6",
                'NOT SETTLED' in text and limit_from(out) is None,
                text[-300:])
    out = run_search(tmp, DriftSensor(1000.0, 9.0),
                     dict(cfg, settled_slope_gf_s=12.0), MAXQ=25)
    text = "\n".join(out)
    ok &= check("and settles with settled_slope_gf_s 12",
                'NOT SETTLED' not in text and 'FAIL' not in text,
                text[-300:])

    print("\nALL TESTS PASSED" if ok else "\nSOME TESTS FAILED")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
