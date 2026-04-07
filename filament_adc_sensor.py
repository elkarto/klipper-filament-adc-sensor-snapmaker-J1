# Filament ADC Sensor
#
# Detects filament presence, jams and slippage via a potentiometer coupled
# to the filament path.  The potentiometer produces a sawtooth voltage on an
# ADC pin as the filament advances.
#
# Algorithm (based on Snapmaker IDEX firmware):
#   Every `check_distance` mm a snapshot of the ADC is taken.  The absolute
#   difference between consecutive snapshots is compared against a threshold
#   derived from `adc_per_mm`.  Individual errors are entered into a shift
#   register; a runout is only triggered when `check_times` consecutive
#   windows all fail.  This makes the sensor robust against the sawtooth
#   reset and brief ADC glitches.
#
# Copyright (C) 2024
# Based on filament_motion_sensor.py (Joshua Wherrett) and
# Snapmaker IDEX firmware (https://github.com/Snapmaker/SnapmakerController-IDEX)
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from . import filament_switch_sensor

CHECK_RUNOUT_TIMEOUT = 1.000   # seconds between runout checks
REPORT_TIME  = 0.300           # ADC report interval (s)
SAMPLE_TIME  = 0.001          # time between individual ADC samples (s)
SAMPLE_COUNT = 8              # samples averaged per report


class _MainsailAlias:
    """Registered as 'filament_switch_sensor <name>' so Mainsail shows the
    sensor in the Filament Sensors section of the miscellaneous panel."""
    def __init__(self, sensor):
        self._sensor = sensor
    def get_status(self, eventtime):
        return self._sensor.get_status(eventtime)


class FilamentAdcSensor:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.extruder_name = config.get('extruder', 'extruder')
        # mm per check interval (Snapmaker default: 2 mm)
        self.check_distance = config.getfloat('check_distance', 2., above=0.)
        # Consecutive failing intervals needed to trigger a runout
        self.check_times = config.getint('check_times', 3, minval=1)
        # Expected ADC change per mm (measure your sensor: delta_adc / delta_mm)
        self.adc_per_mm = config.getfloat('adc_per_mm', 0.02, above=0.)
        # Fraction of expected ADC change below which an interval counts as error
        self.threshold_ratio = config.getfloat('threshold_ratio', 0.5,
                                               above=0., below=1.)

        # ── ADC pin ──────────────────────────────────────────────────────────
        ppins = self.printer.lookup_object('pins')
        self.mcu_adc = ppins.setup_pin('adc', config.get('adc_pin'))
        self.mcu_adc.setup_adc_sample(SAMPLE_TIME, SAMPLE_COUNT)
        self.mcu_adc.setup_adc_callback(REPORT_TIME, self._adc_callback)
        query_adc = self.printer.load_object(config, 'query_adc')
        query_adc.register_adc(config.get_name(), self.mcu_adc)

        # ── Runout helper ────────────────────────────────────────────────────
        self.runout_helper = filament_switch_sensor.RunoutHelper(config)

        # ── Mainsail alias ───────────────────────────────────────────────────
        short_name = config.get_name().split()[-1]
        self.printer.add_object('filament_switch_sensor ' + short_name,
                                _MainsailAlias(self))

        # ── Internal state ───────────────────────────────────────────────────
        self.reactor = self.printer.get_reactor()
        self._last_adc   = None   # most recent ADC reading
        self._start_adc  = None   # ADC snapshot at start of current interval
        self._anchor_pos = None   # extruder pos at start of current interval
        # Shift register: bit=1 means that interval was an error.
        # Runout when the lowest check_times bits are all 1.
        self._err_times  = 0
        self._err_mask   = (1 << self.check_times) - 1
        self._reported_present = True   # last value sent to RunoutHelper
        self.extruder            = None
        self.estimated_print_time = None
        self._timer              = None

        # ── Event handlers ───────────────────────────────────────────────────
        self.printer.register_event_handler(
            'klippy:ready', self._handle_ready)
        self.printer.register_event_handler(
            'idle_timeout:printing', self._handle_printing)
        self.printer.register_event_handler(
            'idle_timeout:ready', self._handle_not_printing)
        self.printer.register_event_handler(
            'idle_timeout:idle', self._handle_not_printing)

    # ── ADC callback ─────────────────────────────────────────────────────────

    def _adc_callback(self, read_time, read_value):
        self._last_adc = read_value

    # ── Extruder position helper ─────────────────────────────────────────────

    def _get_extruder_pos(self, eventtime):
        print_time = self.estimated_print_time(eventtime)
        return self.extruder.find_past_position(print_time)

    # ── next_sample: start a new check interval ───────────────────────────────

    def _next_sample(self, extruder_pos):
        self._anchor_pos = extruder_pos
        self._start_adc  = self._last_adc

    # ── Lifecycle event handlers ─────────────────────────────────────────────

    def _handle_ready(self):
        self.extruder = self.printer.lookup_object(self.extruder_name)
        self.estimated_print_time = (
            self.printer.lookup_object('mcu').estimated_print_time)
        now = self.reactor.monotonic()
        self._timer = self.reactor.register_timer(self._update_event)
        self.runout_helper.note_filament_present(now, True)

    def _handle_printing(self, print_time):
        # Do NOT reset err_times or the current interval here so that
        # consecutive short extrusions without ADC movement accumulate errors.
        self.reactor.update_timer(self._timer, self.reactor.NOW)

    def _handle_not_printing(self, print_time):
        self.reactor.update_timer(self._timer, self.reactor.NEVER)

    # ── Periodic check ────────────────────────────────────────────────────────

    def _update_event(self, eventtime):
        extruder_pos = self._get_extruder_pos(eventtime)

        # Initialise interval on first tick or after retraction resets it.
        if self._anchor_pos is None or self._start_adc is None:
            self._next_sample(extruder_pos)
            return eventtime + CHECK_RUNOUT_TIMEOUT

        extruded = extruder_pos - self._anchor_pos

        # Retraction: pull anchor back so we start fresh on the next advance.
        if extruded < 0:
            self._next_sample(extruder_pos)
            return eventtime + CHECK_RUNOUT_TIMEOUT

        if extruded >= self.check_distance:
            # ── Point-to-point ADC comparison ────────────────────────────────
            # Use actual extruded distance so the threshold scales correctly
            # regardless of how much time elapsed between timer ticks.
            diff     = abs(self._last_adc - self._start_adc)
            expected = extruded * self.adc_per_mm
            is_err   = diff < expected * self.threshold_ratio

            # Shift new result into the error register
            self._err_times = (self._err_times << 1) | (1 if is_err else 0)

            # Runout only when check_times consecutive intervals all failed
            is_filament_present = (
                (self._err_times & self._err_mask) != self._err_mask)
            # Only notify RunoutHelper when the state actually changes so we
            # never re-trigger pause/runout_gcode while stuck in empty state.
            if is_filament_present != self._reported_present:
                self._reported_present = is_filament_present
                self.runout_helper.note_filament_present(eventtime,
                                                         is_filament_present)
            # Start the next interval regardless of pass/fail
            self._next_sample(extruder_pos)

        return eventtime + CHECK_RUNOUT_TIMEOUT

    def get_status(self, eventtime):
        status = self.runout_helper.get_status(eventtime)
        status['adc_value'] = round(self._last_adc, 4) \
            if self._last_adc is not None else None
        return status


def load_config_prefix(config):
    return FilamentAdcSensor(config)
