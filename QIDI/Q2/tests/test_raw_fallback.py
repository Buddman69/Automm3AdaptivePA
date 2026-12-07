"""Off-printer tests for the firmware-1.1.1 load-cell fallback.

Q2 firmware 1.1.1's cs1237.so has no read_origin_data(), so every module that
tared or read force through it stopped before doing anything (issue #1). Each
of those modules now falls back to the raw query_cs1237_read path. These tests
give each module a sensor that has ONLY that raw path, the way 1.1.1's does,
and check the reading it gets back.
"""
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
import qidi_cs_read

MODULES = (qidi_flow_ramp, qidi_flow_bed_search, qidi_pa_measure,
           qidi_pa_bed_measure, qidi_cs_read)


def blob(counts):
    """A raw reply's payload: 24-bit two's complement, little-endian, as
    Stage 3's own decoder reads it."""
    u = counts & 0xFFFFFF
    return bytes([u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF, 0])


class RawCmd:
    """query_cs1237_end_cmd: replies from a script, records what was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    def send(self, args):
        self.sent.append(list(args))
        return self.replies.pop(0)


class Sensor111:
    """The 1.1.1 sensor: an oid and the raw command, no read_origin_data."""

    def __init__(self, replies, oid=7):
        self.oid = oid
        self.query_cs1237_end_cmd = RawCmd(replies)


class SensorNew(Sensor111):
    def read_origin_data(self):
        return 12345.0


def main():
    ok = True

    for mod in MODULES:
        name = mod.__name__
        print("\n== %s ==" % name)
        r = mod._raw_reader(Sensor111([{'data': blob(-380000)}] * 3))
        ok &= check("builds a reader from the raw path", callable(r))
        ok &= check("which decodes a negative reading",
                    r() == -380000.0, repr(r))

        s = Sensor111([{'data': blob(-380000)}, {'data': blob(5000000)},
                       {'data': blob(-380010)}])
        v = mod._raw_reader(s)()
        ok &= check("one torn reply in three is outvoted by the median",
                    v == -380000.0, repr(v))
        ok &= check("and it asks with the oid, register 0, 4 bytes",
                    s.query_cs1237_end_cmd.sent[0] == [7, 0, 4],
                    str(s.query_cs1237_end_cmd.sent))

        s = Sensor111([{}, {'data': b''}, {'data': blob(100)},
                       {'data': blob(102)}, {'data': blob(101)}])
        v = mod._raw_reader(s)()
        ok &= check("empty replies are skipped, not counted as zero",
                    v == 101.0, repr(v))

        s = Sensor111([{}] * mod.RAW_MAX_ATTEMPTS)
        try:
            mod._raw_reader(s)()
            ok &= check("a dead path raises instead of inventing a value",
                        False, "returned")
        except RuntimeError as e:
            ok &= check("a dead path raises instead of inventing a value",
                        'usable' in str(e), str(e))

        ok &= check("no raw command -> no reader",
                    mod._raw_reader(object()) is None)

    print("\n== the stages pick the fallback only when they must ==")

    class Root:
        pass

    class Printer:
        def __init__(self, sensor):
            self.root = Root()
            self.root.sensor_helper = sensor

        def lookup_object(self, name, default=None):
            return self.root

    class GCmd:
        def error(self, m):
            return RuntimeError(m)

    for cls in (qidi_flow_ramp.QidiFlowRamp,
                qidi_flow_bed_search.QidiFlowBedSearch):
        for sensor, want, why in (
                (SensorNew([]), 12345.0, "read_origin_data when it exists"),
                (Sensor111([{'data': blob(-5)}] * 3), -5.0,
                 "the raw path on 1.1.1")):
            obj = cls.__new__(cls)
            obj.printer = Printer(sensor)
            obj.root_name, obj.sensor_attr = 'probe_air', 'sensor_helper'
            got = obj._sensor(GCmd())()
            ok &= check("%s uses %s" % (cls.__name__, why), got == want,
                        repr(got))
        obj = cls.__new__(cls)
        obj.printer = Printer(object())
        obj.root_name, obj.sensor_attr = 'probe_air', 'sensor_helper'
        try:
            obj._sensor(GCmd())
            ok &= check("%s refuses a sensor with neither" % cls.__name__,
                        False, "no error")
        except RuntimeError as e:
            ok &= check("%s refuses a sensor with neither" % cls.__name__,
                        'neither' in str(e), str(e))

    for cls in (qidi_pa_measure.QidiPAMeasure,
                qidi_pa_bed_measure.QidiPABedMeasure):
        obj = cls.__new__(cls)
        obj.printer = Printer(Sensor111([{'data': blob(-9)}] * 3))
        obj.root_name, obj.sensor_attr = 'probe_air', 'sensor_helper'
        sensor, read, raw, oid = obj._parts(GCmd())
        got = read()
        ok &= check("%s tares through the raw path on 1.1.1" % cls.__name__,
                    got == -9.0 and oid == 7, repr((got, oid)))
        obj.printer = Printer(SensorNew([]))
        sensor, read, raw, oid = obj._parts(GCmd())
        ok &= check("%s keeps read_origin_data where it exists"
                    % cls.__name__, read() == 12345.0, repr(read))

    print("\n" + ("ALL TESTS PASSED" if ok else "SOME TESTS FAILED"))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
