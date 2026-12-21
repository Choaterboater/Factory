"""AC13: poll interval follows power state; ACLineStatus mapping."""

import sys

import pytest

from btbattery.ha import Topics
from btbattery.model import Reading
from btbattery.power import ac_line_status_is_battery, on_battery_power
from btbattery.publisher import Publisher, poll_interval, run_loop
from btbattery.state import Tracker
from fakes import Clock, FakeMqttClient


def _loop(on_battery: bool, polls=3):
    clock = Clock(0)
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        clock.t += s

    pub = Publisher(FakeMqttClient(), Topics("pc"), Tracker(clock))
    reads = []

    def read():
        reads.append(clock.t)
        return [Reading("d0491656cd69", "M", 50, "pnp", False)]

    n = run_loop(pub, read, sleep=sleep, on_battery_power=lambda: on_battery,
                 poll_s=60, poll_s_on_battery=300, polls=polls)
    return n, sleeps, reads


def test_ac13_on_battery_sleeps_300():
    n, sleeps, reads = _loop(True)
    assert n == 3 and sleeps == [300, 300] and reads == [0, 300, 600]


def test_ac13_on_ac_sleeps_60():
    _, sleeps, _ = _loop(False)
    assert sleeps == [60, 60]


def test_ac13_ac_line_status_mapping():
    assert ac_line_status_is_battery(0) is True
    assert ac_line_status_is_battery(1) is False
    assert ac_line_status_is_battery(255) is False


def test_power_query_failure_falls_back_to_ac():
    def boom():
        raise OSError("no power info")

    assert poll_interval(boom, 60, 300) == 60


def test_reader_error_does_not_stop_loop():
    clock = Clock(0)
    calls = []

    def read():
        calls.append(1)
        raise OSError("bluetooth service down")

    pub = Publisher(FakeMqttClient(), Topics("pc"), Tracker(clock))
    assert run_loop(pub, read, sleep=lambda s: None, on_battery_power=lambda: False,
                    polls=2) == 2
    assert len(calls) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="GetSystemPowerStatus is Windows-only")
def test_on_battery_power_live_returns_bool():
    assert isinstance(on_battery_power(), bool)
