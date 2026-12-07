# qidi_step_queue.py - keep more steps queued ahead, so a host stall does not
#                      empty the queue and slip the X/Y servos
#
# Copyright (C) 2026  Budd
# Licensed under PolyForm Strict 1.0.0 - see LICENSE.md.
#
# WHY
#   Klipper 0.14's motion_queuing (which Valve Oil's Klipper uses) generates
#   steps only 0.45-0.70 s ahead of the print (BGFLUSH_SG_LOW_TIME /
#   BGFLUSH_SG_HIGH_TIME). QIDI's older Klipper generates them as moves leave
#   the look-ahead, 1-2 s ahead. On this printer the main loop sometimes
#   stalls for 0.3-0.7 s; on 2026-12-01 one stall of 0.716 s emptied the queue
#   and the restart slipped X by 15 and Y by 10 step cycles mid-print. With
#   QIDI's Klipper, 20-25 November, print_stall stayed 0.
#
#   Steps already generated are sent to the MCU by Klipper's background serial
#   thread, which keeps running through a stall of the Python main loop. So
#   generating further ahead lets the print ride out longer stalls.
#
# HOW
#   The two limits are module-level constants that the flush handler reads
#   each time it runs. This module sets them at startup. No Valve Oil file is
#   changed: Valve Oil's launcher refuses to start its Klipper if any of its
#   files differ from what it installed (tried 2026-12-02; it fell back to
#   QIDI's Klipper).
#
#   Steps can only be generated for moves already in the trapq, and pressure-
#   advance changes are applied as moves enter the trapq, so a longer window
#   cannot run steps ahead of a SET_PRESSURE_ADVANCE. The effective window is
#   the smaller of `high` and what the look-ahead holds.
#
#   On QIDI's Klipper there is no motion_queuing and this does nothing.
#
#   IT ONLY EVER RAISES THE WINDOW. Valve Oil 26.11.30.1 moved the same two
#   constants to 1.95 / 2.20 s itself (and toolhead's BUFFER_TIME_HIGH to
#   2.5). Setting ours unconditionally would then have SHORTENED the queue to
#   1.25 / 1.50. Each limit is set to whichever is further ahead, Klipper's or
#   ours, so on a current Valve Oil this changes nothing and says so.
#
# USAGE
#   [qidi_step_queue]
#   #low: 1.25     refill when generated steps fall to this far ahead (s)
#   #high: 1.5     refill up to this far ahead (s); high - low is the batch
#
#   QIDI_STEP_QUEUE     report what is in effect

import logging
import sys

LOW_NAME = 'BGFLUSH_SG_LOW_TIME'
HIGH_NAME = 'BGFLUSH_SG_HIGH_TIME'


class QidiStepQueue:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.low = config.getfloat('low', 1.25, minval=0.45, maxval=3.0)
        self.high = config.getfloat('high', 1.5, above=self.low, maxval=3.5)
        self.status = "not applied yet"
        self.applied = None
        self.printer.register_event_handler('klippy:connect', self._apply)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('QIDI_STEP_QUEUE', self.cmd_QIDI_STEP_QUEUE,
                               desc=self.cmd_QIDI_STEP_QUEUE_help)

    def _module(self):
        mq = self.printer.lookup_object('motion_queuing', None)
        if mq is None:
            return None
        return sys.modules.get(type(mq).__module__)

    def _apply(self):
        mod = self._module()
        if mod is None or not hasattr(mod, LOW_NAME) \
                or not hasattr(mod, HIGH_NAME):
            self.status = ("no motion_queuing step-generation window here"
                           " (QIDI's Klipper?) - nothing changed")
            logging.info("qidi_step_queue: %s", self.status)
            return
        was = (getattr(mod, LOW_NAME), getattr(mod, HIGH_NAME))
        low, high = max(was[0], self.low), max(was[1], self.high)
        if (low, high) == was:
            self.status = ("Klipper already generates steps %.2f-%.2f s"
                           " ahead, at least %.2f-%.2f - left as it is"
                           % (was + (self.low, self.high)))
            logging.info("qidi_step_queue: %s", self.status)
            return
        setattr(mod, LOW_NAME, low)
        setattr(mod, HIGH_NAME, high)
        self.applied = was
        self.status = ("steps generated %.2f-%.2f s ahead (Klipper's"
                       " default %.2f-%.2f)" % ((low, high) + was))
        logging.info("qidi_step_queue: %s", self.status)

    cmd_QIDI_STEP_QUEUE_help = "Report the step-generation window in effect"

    def cmd_QIDI_STEP_QUEUE(self, gcmd):
        mod = self._module()
        if mod is not None and hasattr(mod, LOW_NAME):
            gcmd.respond_info("qidi_step_queue: now %.2f-%.2f s; %s" % (
                getattr(mod, LOW_NAME), getattr(mod, HIGH_NAME), self.status))
        else:
            gcmd.respond_info("qidi_step_queue: " + self.status)

    def get_status(self, eventtime=None):
        return {'low': self.low, 'high': self.high,
                'active': self.applied is not None}


def load_config(config):
    return QidiStepQueue(config)
