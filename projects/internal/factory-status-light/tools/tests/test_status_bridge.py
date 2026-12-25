"""Unit tests for tools/status_bridge.py with a fake serial port, a fake fetch, a fixed clock and a
recording sleep. No board, no dashboard and no real waiting (SPEC feature 5, criteria 20-27)."""
from __future__ import annotations

import io
import json
import socket
import sys
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_bridge as sb  # noqa: E402

NOW = datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc)


def clock():
    return NOW


def hb(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def status(**over):
    base = {"paused": False, "heartbeat": hb(10), "agents": [], "board": {"running": 0, "failed": 0}}
    base.update(over)
    return base


def line(payload) -> str:
    return sb.build_line(payload, NOW)


def fields(text: str) -> dict:
    words = text.split()
    assert words[0] == "S"
    return dict(w.split("=", 1) for w in words[1:])


class FakeSerial:
    """Records every attribute set and call, in order, into a shared event list. The board never sends
    anything back (release 3 added the read side the bridge polls for ACK lines)."""

    in_waiting = 0

    def __init__(self, events, fail_open=False, good_writes=None):
        object.__setattr__(self, "events", events)
        object.__setattr__(self, "fail_open", fail_open)
        object.__setattr__(self, "good_writes", good_writes)  # None: never fails
        object.__setattr__(self, "written", [])

    def __setattr__(self, name, value):
        self.events.append(("set", name, value))
        object.__setattr__(self, name, value)

    def open(self):
        self.events.append(("open",))
        if self.fail_open:
            raise serial.SerialException("could not open port 'COM99'")

    def write(self, data):
        self.events.append(("write", data))
        if self.good_writes is not None and len(self.written) >= self.good_writes:
            raise serial.SerialException("write failed: device unplugged")
        self.written.append(data)
        return len(data)

    def read(self, n):
        self.events.append(("read", n))
        return b""

    def close(self):
        self.events.append(("close",))


class FakeSerialFactory:
    """Each call makes a FakeSerial. `plan` lists per-call behaviour: "ok", "open_fails", or an int n
    (n good writes, then every write raises, as when the board is unplugged)."""

    def __init__(self, plan=None):
        self.plan = list(plan or [])
        self.calls = 0
        self.events = []
        self.ports = []

    def __call__(self):
        kind = self.plan[self.calls] if self.calls < len(self.plan) else "ok"
        self.calls += 1
        port = FakeSerial(self.events, fail_open=kind == "open_fails",
                          good_writes=kind if isinstance(kind, int) else None)
        self.ports.append(port)
        return port

    def written(self):
        return [data for port in self.ports for data in port.written]


class Sleeps(list):
    def __call__(self, seconds):
        self.append(seconds)


def run(factory, fetch=lambda: status(), polls=5, sleep=None, interval=2.0):
    sleep = sleep if sleep is not None else Sleeps()
    code = sb.run("COM5", fetch, interval=interval, serial_factory=factory, sleep=sleep, now=clock,
                  max_polls=polls)
    return code, sleep


# ---- criterion 20: exact line, board.failed ignored --------------------------------------------------

def test_c20_idle_status_exact_line_ignores_board_failed():
    payload = {"paused": False, "heartbeat": hb(10), "agents": [], "board": {"running": 0, "failed": 7}}
    assert line(payload) == "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"


def test_c20_paused_truthy_gives_paused_1():
    assert fields(line(status(paused=True)))["paused"] == "1"


def test_non_object_response_gives_no_line():
    assert line([1, 2]) is None
    assert line("S running=1") is None


# ---- criterion 21: running --------------------------------------------------------------------------

def test_c21_running_from_board_count():
    assert fields(line(status(board={"running": 1, "failed": 0})))["running"] == "1"


def test_c21_running_from_agent_status():
    payload = status(agents=[{"name": "volt", "status": "idle"}, {"name": "shell", "status": "running"}])
    assert fields(line(payload))["running"] == "1"


def test_c21_not_running_when_board_zero_and_no_running_agent():
    assert fields(line(status(agents=[{"name": "volt", "status": "idle"}])))["running"] == "0"


def test_running_ignores_malformed_board_and_agents():
    payload = status(board={"running": "3"}, agents=["running", None, {"status": "done"}])
    assert fields(line(payload))["running"] == "0"
    assert fields(line(status(board=None, agents=None)))["running"] == "0"


# ---- criterion 22: failed only from last_finished --------------------------------------------------

@pytest.mark.parametrize("last, want", [({"status": "failed"}, "1"), ({"status": "done"}, "0"),
                                        (None, "0"), ("failed", "0")])
def test_c22_failed_only_from_last_finished(last, want):
    payload = status(board={"running": 0, "failed": 5})
    if last is not None:
        payload["last_finished"] = last
    assert fields(line(payload))["failed"] == want


# ---- criterion 23: daemon from heartbeat age -------------------------------------------------------

@pytest.mark.parametrize("heartbeat, want", [
    (hb(119), "1"),
    (hb(120), "1"),                       # "more than 120 s" is what turns it off
    (hb(121), "0"),
    (None, "0"),
    ("garbage", "0"),
    (12345, "0"),
    ("2026-12-18T09:59:50Z", "1"),        # Z suffix (Python 3.10's fromisoformat rejects it)
    ("2026-12-18T09:59:50", "1"),         # naive: read as UTC
    ("2026-12-18T04:59:50-05:00", "1"),   # other offset, same instant
])
def test_c23_daemon_from_heartbeat(heartbeat, want):
    assert fields(line(status(heartbeat=heartbeat)))["daemon"] == want


def test_c23_missing_heartbeat_gives_daemon_0():
    payload = status()
    del payload["heartbeat"]
    assert fields(line(payload))["daemon"] == "0"


# ---- criterion 24: fetch errors send nothing ----------------------------------------------------------

@pytest.mark.parametrize("exc", [
    urllib.error.URLError("connection refused"),
    socket.timeout("timed out"),
    TimeoutError("timed out"),
    json.JSONDecodeError("Expecting value", "{not json", 0),
    urllib.error.HTTPError("http://x", 500, "boom", {}, io.BytesIO(b"")),
])
def test_c24_fetch_error_writes_nothing_and_does_not_raise(exc):
    def fetch():
        raise exc

    factory = FakeSerialFactory()
    code, sleeps = run(factory, fetch=fetch, polls=3)
    assert code == 0
    assert factory.written() == []
    assert sleeps == [2.0, 2.0, 2.0]
    assert sb.poll_once(fetch, clock) is None


def test_fetch_status_rejects_non_200(monkeypatch):
    class Resp(io.BytesIO):
        status = 204

    monkeypatch.setattr(sb.urllib.request, "urlopen", lambda url, timeout: Resp(b"{}"))
    with pytest.raises(ValueError):
        sb.fetch_status("http://127.0.0.1:1/api/status")


def test_fetch_status_uses_1_5_s_timeout(monkeypatch):
    seen = {}

    class Resp(io.BytesIO):
        status = 200

    def urlopen(url, timeout):
        seen["timeout"] = timeout
        return Resp(b'{"paused": true}')

    monkeypatch.setattr(sb.urllib.request, "urlopen", urlopen)
    assert sb.fetch_status("http://x/api/status") == {"paused": True}
    assert seen["timeout"] == 1.5


# ---- criterion 25: port opened once, DTR/RTS low before open ------------------------------------------

def test_c25_port_opened_once_over_five_polls():
    factory = FakeSerialFactory()
    code, sleeps = run(factory, polls=5)
    assert code == 0
    assert factory.calls == 1
    assert factory.events.count(("open",)) == 1
    assert factory.written() == [b"S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"] * 5
    assert sleeps == [2.0] * 5


def test_c25_dtr_rts_false_and_settings_before_open():
    factory = FakeSerialFactory()
    run(factory, polls=1)
    events = factory.events
    opened = events.index(("open",))
    before = events[:opened]
    assert ("set", "dtr", False) in before
    assert ("set", "rts", False) in before
    assert ("set", "baudrate", 115200) in before
    assert ("set", "port", "COM5") in before
    # nothing ever sets DTR or RTS high
    assert not [e for e in events if e[:2] in (("set", "dtr"), ("set", "rts")) and e[2] is not False]


def test_c25_port_closed_when_loop_ends():
    factory = FakeSerialFactory()
    run(factory, polls=2)
    assert factory.events[-1] == ("close",)


# ---- criterion 26: write error closes, backoff 2,4,8,16,30,30, resets -------------------------------

LINE = b"S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"


def test_c26_write_error_closes_backs_off_and_resets():
    # port 1: two good writes, then unplugged; ports 2-6: open fails (5 times); port 7: one good write,
    # then fails again; port 8: fine.
    factory = FakeSerialFactory([2] + ["open_fails"] * 5 + [1, "ok"])
    code, sleeps = run(factory, polls=12)
    assert code == 0
    assert sleeps == [
        2.0, 2.0,              # polls 1-2 written, normal interval
        2, 4, 8, 16, 30, 30,   # poll 3 write fails, polls 4-8 open fails: backoff
        2.0,                   # poll 9 reopens and writes: back to the interval
        2,                     # poll 10 write fails again: backoff restarted at 2
        2.0, 2.0,              # polls 11-12 on port 8
    ]
    assert factory.written() == [LINE] * 5
    # the failed port was closed before the next one was built
    events = factory.events
    fail_at = [k for k, e in enumerate(events) if e == ("write", LINE)][2]  # third write: the failed one
    assert events[fail_at + 1] == ("close",)


def test_c26_backoff_stays_at_30():
    link = sb.SerialLink("COM5", FakeSerialFactory())
    assert [link.next_backoff() for _ in range(8)] == [2, 4, 8, 16, 30, 30, 30, 30]


# ---- criterion 27: a port that does not exist is retried -----------------------------------------------

def test_c27_missing_port_retried_with_backoff_without_crashing():
    factory = FakeSerialFactory(["open_fails"] * 6)
    code, sleeps = run(factory, polls=6)
    assert code == 0
    assert sleeps == [2, 4, 8, 16, 30, 30]
    assert factory.calls == 6
    assert factory.written() == []


def test_c27_factory_itself_raising_is_retried():
    calls = Sleeps()

    def factory():
        calls.append(1)
        raise serial.SerialException("could not open port 'COM99': FileNotFoundError")

    code, sleeps = run(factory, polls=3)
    assert code == 0
    assert sleeps == [2, 4, 8]
    assert len(calls) == 3


def test_fetch_failure_while_port_down_does_not_touch_port():
    def fetch():
        raise urllib.error.URLError("refused")

    factory = FakeSerialFactory()
    run(factory, fetch=fetch, polls=3)
    assert factory.calls == 0


# ---- CLI paths not covered by the black-box tests -----------------------------------------------------

def test_once_writes_line_to_port_and_prints_it():
    factory = FakeSerialFactory()
    out = io.StringIO()
    code = sb.run("COM5", lambda: status(paused=True), once=True, serial_factory=factory, sleep=Sleeps(),
                  now=clock, out=out)
    assert code == 0
    assert out.getvalue() == "S running=0 paused=1 failed=0 daemon=1 blocked=0 count=0\n"
    assert factory.written() == [b"S running=0 paused=1 failed=0 daemon=1 blocked=0 count=0\n"]
    assert factory.events[-1] == ("close",)


def test_once_with_unopenable_port_exits_1_without_sleeping():
    sleeps = Sleeps()
    code = sb.run("COM99", lambda: status(), once=True, serial_factory=FakeSerialFactory(["open_fails"]),
                  sleep=sleeps, now=clock, out=io.StringIO())
    assert code == 1
    assert sleeps == []


def test_ctrl_c_closes_port_and_exits_0(monkeypatch):
    factory = FakeSerialFactory()

    def sleep(_):
        raise KeyboardInterrupt

    real_run = sb.run

    def fake_run(port, fetch, **kw):
        return real_run(port, lambda: status(), serial_factory=factory, sleep=sleep, now=clock)

    monkeypatch.setattr(sb, "run", fake_run)
    assert sb.main(["--port", "COM5"]) == 0
    assert factory.events[-1] == ("close",)


@pytest.mark.parametrize("bad", ["0", "-1", "abc"])
def test_interval_must_be_positive(bad):
    with pytest.raises(SystemExit) as exc:
        sb.main(["--dry-run", "--interval", bad])
    assert exc.value.code == 2
