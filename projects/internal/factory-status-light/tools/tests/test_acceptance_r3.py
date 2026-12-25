"""Sentinel's acceptance tests for release 3, the bridge half (SPEC.md criteria 27, 29 and 30).

Independent of the builder's test_count_ack.py:
- criterion 27 through the real command (`status_bridge.py --once --dry-run` in a subprocess against a fake
  dashboard), so the path through main() and fetch_status() is covered too;
- criterion 29 as a model-based fuzz: random board output (bare ACK lines, ESP_LOG lines, near misses,
  CRLF and LF) cut into random chunks and read through a fake serial, compared with a reference written
  from the SPEC rule "the whole line must be ACK count=(0|[1-9][0-9]?)";
- criterion 30 with a strict fake serial that fails the test if `read` is ever asked for more than
  `in_waiting`, plus the log order (written line first, then the ack message).
"""
from __future__ import annotations

import io
import json
import random
import re
import sys
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import status_bridge as sb  # noqa: E402
from conftest import assert_protocol_line  # noqa: E402
from test_acceptance_cli import FakeDashboard, run_bridge  # noqa: E402

OK = {"ok": True, "checked": "2026-12-25T08:59:00+00:00"}


def body(unshipped="DROP", failed_builds="DROP", github=OK) -> dict:
    b = {"paused": False, "heartbeat": datetime.now(timezone.utc).isoformat(), "agents": [],
         "board": {"running": 0}, "github": github}
    if unshipped != "DROP":
        b["unshipped"] = unshipped
    if failed_builds != "DROP":
        b["failed_builds"] = failed_builds
    return b


# ---- criterion 27 through the real command -------------------------------------------------------------

CASES = [
    (body(19, 0), "blocked=1 count=19"),
    (body(150, 0), "blocked=1 count=99"),
    (body(3, 2), "blocked=1 count=5"),
    (body(0, 1), "blocked=1 count=1"),
    (body(0, 0), "blocked=0 count=0"),
    (body(0, 0, github={"ok": False, "checked": None}), "blocked=1 count=0"),
    (body(), "blocked=0 count=0"),                          # an older dashboard: neither key
    (body(4), "blocked=1 count=4"),                         # release 2 dashboard: no failed_builds
] + [(body(bad, 0), "blocked=0 count=0") for bad in (-1, 2.0, "3", True, None)] \
  + [(body(0, bad), "blocked=0 count=0") for bad in (-1, 2.0, "3", True, None)] \
  + [(body(bad, 2), "blocked=1 count=2") for bad in (-1, 2.0, "3", True, None)]


@pytest.mark.parametrize("payload, want", CASES)
def test_c27_real_command_prints_count(payload, want):
    dash = FakeDashboard(json.dumps(payload).encode())
    try:
        r = run_bridge("--once", "--dry-run", "--url", dash.url)
    finally:
        dash.close()
    assert r.returncode == 0, r.stderr
    assert_protocol_line(r.stdout)
    assert r.stdout == f"S running=0 paused=0 failed=0 daemon=1 {want}\n"


def test_c27_random_counts_match_the_rule():
    """count = min(99, valid(unshipped) + valid(failed_builds)); blocked = signed out or count > 0."""
    rnd = random.Random(1225)
    values = [0, 1, 5, 9, 50, 98, 99, 100, 10**6, -3, 0.0, 7.0, "2", True, False, None, [], {}, "DROP"]
    now = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
    for _ in range(3000):
        u, f = rnd.choice(values), rnd.choice(values)
        gh = rnd.choice([OK, {"ok": False}, {"ok": None}, None, "DROP", {"ok": 0}])
        p = body(u, f, gh)
        p["heartbeat"] = (now - timedelta(seconds=1)).isoformat()
        if gh == "DROP":
            del p["github"]

        def valid(v):
            return v if type(v) is int and v > 0 else 0
        count = min(99, valid(u) + valid(f))
        blocked = int((isinstance(gh, dict) and gh.get("ok") is False) or count > 0)
        line = sb.build_line(p, now)
        assert line.endswith(f" blocked={blocked} count={count}\n"), (u, f, gh, line)


# ---- criterion 29: read_acks, model-based fuzz ---------------------------------------------------------

class StrictSerial:
    """A fake port whose `read(n)` fails the test unless 0 < n <= in_waiting (criterion 30's rule)."""

    def __init__(self):
        self.pending = bytearray()
        self.written: list[bytes] = []
        self.events: list[str] = []
        self.port = self.baudrate = self.dtr = self.rts = None
        self.is_open = False

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False

    def write(self, data):
        self.written.append(bytes(data))
        self.events.append("write")

    @property
    def in_waiting(self):
        return len(self.pending)

    def read(self, n):
        assert 0 < n <= len(self.pending), f"read({n}) with {len(self.pending)} waiting: would block"
        out, self.pending[:] = bytes(self.pending[:n]), self.pending[n:]
        self.events.append("read")
        return out


def open_link(ser) -> sb.SerialLink:
    link = sb.SerialLink("COMX", lambda: ser)
    assert link.send("S running=0 paused=0 failed=0 daemon=1 blocked=1 count=3\n")
    return link


ACK_LINE = re.compile(rb"ACK count=(0|[1-9][0-9]?)")


def random_board_output(rnd: random.Random) -> list[bytes]:
    """Lines (without endings) the board might send, ACK lines and near misses mixed in."""
    out = []
    for _ in range(rnd.randrange(1, 30)):
        n = rnd.randrange(0, 120)
        out.append(rnd.choice([
            b"ACK count=%d" % n,
            b"ACK count=%d" % rnd.randrange(0, 100),
            b"I (%d) status-light: ack taken" % rnd.randrange(10**6),
            b"I (%d) status-light: ACK count=%d" % (rnd.randrange(99), n % 100),
            b"xACK count=4", b"ACK count=07", b"ACK count=-1", b"ACK count=", b"ACK count=4 ", b" ACK count=4",
            b"ACK  count=4", b"ack count=4", b"", b"\x00\xffACK count=4",
            b"ACK count=%d\r" % (n % 100),  # CR before the LF is a valid ending
        ]))
    return out


def reference_acks(lines: list[bytes]) -> list[int]:
    acks = []
    for line in lines:
        if line.endswith(b"\r"):
            line = line[:-1]
        m = ACK_LINE.fullmatch(line)
        if m:
            acks.append(int(m.group(1)))
    return acks


def test_c29_fuzz_random_chunks_match_reference():
    rnd = random.Random(20261225)
    total = 0
    for trial in range(1500):
        lines = random_board_output(rnd)
        stream = b"".join(l + b"\n" for l in lines)
        ser = StrictSerial()
        link = open_link(ser)
        got = []
        i = 0
        while i < len(stream):
            k = rnd.randrange(1, 40)
            ser.pending += stream[i:i + k]
            i += k
            got += link.read_acks()
            if rnd.random() < 0.3:  # a poll with nothing waiting reads nothing
                got += link.read_acks()
        want = reference_acks(lines)
        assert got == want, f"trial {trial}: {stream!r}"
        total += len(want)
    assert total > 2000  # the generator produced plenty of valid ACK lines


def test_c29_overlong_partial_dropped_then_next_line_read():
    ser = StrictSerial()
    link = open_link(ser)
    ser.pending += b"A" * 300  # no newline yet: over 256 buffered
    assert link.read_acks() == []
    ser.pending += b"ACK count=4\nACK count=5\n"  # tail of the long line, then a good line
    assert link.read_acks() == [5]


def test_c29_oserror_closes_and_reopens_cleanly():
    ser = StrictSerial()
    link = open_link(ser)
    ser.pending += b"ACK cou"
    assert link.read_acks() == []

    def boom(n):
        raise OSError("device gone")
    ser.read = boom
    ser.pending += b"nt=1\n"  # something waiting, so read() is called and raises
    assert link.read_acks() == []
    assert link.ser is None and not ser.is_open
    # a fresh port must not join the old half line onto new bytes
    ser2 = StrictSerial()
    link.serial_factory = lambda: ser2
    assert link.send("S running=0 paused=0 failed=0 daemon=1 blocked=1 count=3\n")
    ser2.pending += b"nt=9\nACK count=2\n"
    assert link.read_acks() == [2]


# ---- criterion 30: run() logs the ack after the write, never blocks, dry-run never reads -----------------

def test_c30_run_logs_after_write_and_reads_only_waiting():
    ser = StrictSerial()
    ser.pending += b"I (9) status-light: ack taken\r\nACK count=7\r\n"
    payload = body(7, 0)
    err = io.StringIO()
    with redirect_stderr(err):
        rc = sb.run("COMX", lambda: payload, serial_factory=lambda: ser, sleep=lambda s: None, max_polls=3)
    assert rc == 0
    assert ser.written[0].endswith(b" blocked=1 count=7\n")
    assert ser.events[:2] == ["write", "read"]
    assert err.getvalue().count("status_bridge: board acknowledged count=7") == 1


def test_c30_dry_run_never_reads(capsys):
    ser = StrictSerial()
    ser.pending += b"ACK count=7\n"
    made = []
    rc = sb.run(None, lambda: body(1, 0), dry_run=True, serial_factory=lambda: made.append(1) or ser,
                sleep=lambda s: None, max_polls=2)
    assert rc == 0 and made == [] and "read" not in ser.events
    assert capsys.readouterr().out.count(" count=1\n") == 2


def test_c30_ack_answering_this_polls_line_is_logged_in_the_same_poll():
    """The board answers right after the line arrives; run() must read after writing, in that one poll."""
    ser = StrictSerial()
    real_write = ser.write

    def write_then_board_answers(data):
        real_write(data)
        ser.pending += b"ACK count=4\n"
    ser.write = write_then_board_answers
    err = io.StringIO()
    with redirect_stderr(err):
        rc = sb.run("COMX", lambda: body(4, 0), serial_factory=lambda: ser, sleep=lambda s: None, max_polls=1)
    assert rc == 0
    assert "status_bridge: board acknowledged count=4" in err.getvalue()
