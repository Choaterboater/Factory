"""Sentinel's acceptance tests for SPEC criteria 25-27 (serial link) via the injection API that SPEC
feature 5 requires: run(port, fetch, serial_factory=, sleep=, now=, max_polls=).

Independent of the builder's fakes in test_status_bridge.py. Includes a seeded model-based fuzz:
random sequences of good writes, unplugs and failed opens, checked against a reference model of the
SPEC backoff rule after every run.
"""
from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_bridge as sb  # noqa: E402

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
STATUS = {"paused": False, "heartbeat": (NOW - timedelta(seconds=5)).isoformat(),
          "agents": [], "board": {"running": 0}}
LINE = b"S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"


class Port:
    """Fake serial.Serial. `script` is a shared list of outcomes consumed in order:
    'open_fail' (open raises), 'ok' (a write succeeds), 'unplug' (a write raises)."""

    def __init__(self, world):
        self.world = world
        self.log = []          # attribute sets and calls, in order
        self.is_open = False
        self._attrs = {}

    def __setattr__(self, name, value):
        if name in ("baudrate", "dtr", "rts", "port"):
            self.log.append(("set", name, value))
            self._attrs[name] = value
        object.__setattr__(self, name, value)

    def open(self):
        self.log.append(("open",))
        self.world.opens.append(self)
        if self.world.next() == "open_fail":
            raise serial.SerialException("could not open port")
        assert not any(p.is_open for p in self.world.ports if p is not self), "two ports open at once"
        self.is_open = True

    def write(self, data):
        assert self.is_open, "write on a port that is not open"
        self.log.append(("write", data))
        if self.world.next() == "unplug":
            raise serial.SerialException("WriteFile failed (device unplugged)")
        self.world.written.append(data)
        return len(data)

    in_waiting = 0  # release 3: the board sends nothing back in these tests

    def read(self, n):
        assert self.is_open, "read on a port that is not open"
        self.log.append(("read", n))
        return b""

    def close(self):
        self.log.append(("close",))
        self.is_open = False


class World:
    def __init__(self, script):
        self.script = list(script)
        self.ports, self.opens, self.written, self.sleeps = [], [], [], []

    def next(self):
        return self.script.pop(0) if self.script else "ok"

    def factory(self):
        p = Port(self)
        self.ports.append(p)
        return p


def run(world, polls, interval=2.0):
    return sb.run("COM7", lambda: STATUS, interval=interval, serial_factory=world.factory,
                  sleep=world.sleeps.append, now=lambda: NOW, max_polls=polls)


def test_c25_one_port_one_open_dtr_rts_low_before_open():
    w = World([])
    assert run(w, 5) == 0
    assert len(w.ports) == 1 and len(w.opens) == 1
    log = w.ports[0].log
    i_open = log.index(("open",))
    before = {e[1]: e[2] for e in log[:i_open] if e[0] == "set"}
    assert before == {"baudrate": 115200, "dtr": False, "rts": False, "port": "COM7"}
    # port must be set last: assigning port on an already-configured Serial must not open it early
    assert [e for e in log[:i_open] if e[0] == "set"][-1][1] == "port"
    assert w.written == [LINE] * 5
    assert w.sleeps == [2.0] * 5
    assert log[-1] == ("close",)  # closed when the loop ends


def test_c26_unplug_closes_port_then_exact_backoff_then_reset():
    # script items: open() and each write() consume one.
    # poll 1: open ok, write ok | poll 2: unplug | polls 3-8: reopen fails x6
    # poll 9: open ok, write ok | poll 10: write ok | poll 11: unplug | poll 12: reopen fails
    w = World(["ok", "ok", "unplug"] + ["open_fail"] * 6 + ["ok", "ok", "ok", "unplug", "open_fail"])
    run(w, 12)
    first = w.ports[0]
    assert first.log[-2:] == [("write", LINE), ("close",)]  # failed port closed straight away
    assert w.sleeps == [2.0, 2, 4, 8, 16, 30, 30, 30, 2.0, 2.0, 2, 4]  # backoff, then reset to 2
    assert w.written == [LINE] * 3
    assert len(w.ports) == 1 + 6 + 1 + 1  # a fresh Serial() per reconnect attempt


def test_c27_nonexistent_port_with_real_pyserial_is_retried():
    """No fake at all: the bridge's default factory and a COM port that does not exist."""
    sleeps = []
    code = sb.run("COM250" if sys.platform == "win32" else "/dev/ttyNOPE250", lambda: STATUS,
                  sleep=sleeps.append, now=lambda: NOW, max_polls=7)
    assert code == 0
    assert sleeps == [2, 4, 8, 16, 30, 30, 30]


def _model(script, polls):
    """Reference model of SPEC feature 4: one write per poll; on any serial error close and wait
    2,4,8,16,30,30..; after a good write the wait is the interval and the backoff resets."""
    script = list(script)
    nxt = lambda: script.pop(0) if script else "ok"
    port_open, failures, sleeps, written = False, 0, [], 0
    for _ in range(polls):
        ok = True
        if not port_open:
            if nxt() == "open_fail":
                ok = False
            else:
                port_open = True
        if ok:
            if nxt() == "unplug":
                ok, port_open = False, False
            else:
                written += 1
        if ok:
            failures = 0
            sleeps.append(2.0)
        else:
            sleeps.append((2, 4, 8, 16, 30)[min(failures, 4)])
            failures += 1
    return sleeps, written


@pytest.mark.parametrize("seed", range(300))
def test_c25_c27_model_fuzz(seed):
    rng = random.Random(seed)
    script = [rng.choice(["ok", "ok", "ok", "unplug", "open_fail"]) for _ in range(rng.randint(0, 40))]
    polls = rng.randint(1, 30)
    w = World(script)
    assert run(w, polls) == 0
    want_sleeps, want_written = _model(script, polls)
    assert w.sleeps == want_sleeps, (seed, script)
    assert len(w.written) == want_written
    for p in w.ports:
        i = p.log.index(("open",))
        sets = {e[1]: e[2] for e in p.log[:i] if e[0] == "set"}
        assert sets.get("dtr") is False and sets.get("rts") is False, "DTR/RTS not low before open()"
        assert p.log.count(("open",)) == 1, "a port object was reopened instead of rebuilt"
        assert not p.is_open, "port left open after the loop / after an error"
