"""Release 3: how many builds need you (count=) and the board's BOOT acknowledge (SPEC.md criteria 6 and
27-32). The bridge half: build_line's count and wider blocked, SerialLink.read_acks() and the log in run(),
plus the README / board.h / WIRING.md checks."""
from __future__ import annotations

import io
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_bridge as sb  # noqa: E402
import conftest  # noqa: E402

PROJECT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 25, 9, 0, 0, tzinfo=timezone.utc)
OK_GITHUB = {"ok": True, "checked": "2026-12-25T08:59:00+00:00"}


def payload(unshipped=0, failed_builds=0, github=None, **over) -> dict:
    """A live, idle factory. "DROP" as a count removes that key."""
    body = {"paused": False, "heartbeat": (NOW - timedelta(seconds=5)).isoformat(), "agents": [],
            "board": {"running": 0}, "github": OK_GITHUB if github is None else github,
            "unshipped": unshipped, "failed_builds": failed_builds}
    for key in ("unshipped", "failed_builds"):
        if body[key] == "DROP":
            del body[key]
    body.update(over)
    return body


def tail(body) -> str:
    """The last two fields of the built line: "blocked=<b> count=<n>"."""
    return " ".join(sb.build_line(body, NOW).split()[-2:])


# ---- criterion 27: count and the wider blocked -------------------------------------------------------

@pytest.mark.parametrize("unshipped, failed_builds, want", [
    (19, 0, "blocked=1 count=19"),
    (150, 0, "blocked=1 count=99"),
    (3, 2, "blocked=1 count=5"),
    (0, 1, "blocked=1 count=1"),   # a failed build alone now makes the light magenta
    (0, 0, "blocked=0 count=0"),
    (60, 60, "blocked=1 count=99"),
    (99, 0, "blocked=1 count=99"),
    (9, 0, "blocked=1 count=9"),
])
def test_r3_c27_count_is_unshipped_plus_failed_capped(unshipped, failed_builds, want):
    assert tail(payload(unshipped, failed_builds)) == want


def test_r3_c27_exact_line_for_todays_factory():
    assert sb.build_line(payload(19, 0), NOW) == "S running=0 paused=0 failed=0 daemon=1 blocked=1 count=19\n"


def test_r3_c27_signed_out_with_no_builds_is_blocked_count_0():
    assert tail(payload(0, 0, github={"ok": False, "checked": None})) == "blocked=1 count=0"


@pytest.mark.parametrize("bad", [-1, 2.0, "3", True, None, "DROP", [4], {"n": 5}, 0.5])
@pytest.mark.parametrize("key", ["unshipped", "failed_builds"])
def test_r3_c27_malformed_counts_count_as_0(key, bad):
    other = 2
    body = payload(**{key: bad, ("failed_builds" if key == "unshipped" else "unshipped"): other})
    assert tail(body) == "blocked=1 count=2"
    body = payload(**{key: bad, ("failed_builds" if key == "unshipped" else "unshipped"): 0})
    assert tail(body) == "blocked=0 count=0"


def test_r3_c27_count_does_not_change_other_fields():
    words = sb.build_line(payload(7, 4, paused=True, board={"running": 1}), NOW).split()
    assert words[:6] == ["S", "running=1", "paused=1", "failed=0", "daemon=1", "blocked=1"]
    assert words[6] == "count=11"


def test_r3_c27_daemon_down_still_carries_count():
    body = payload(5, 0, heartbeat=(NOW - timedelta(seconds=600)).isoformat())
    assert sb.build_line(body, NOW) == "S running=0 paused=0 failed=0 daemon=0 blocked=1 count=5\n"


# ---- criterion 28: conftest checks the six-field form --------------------------------------------------

def test_r3_c28_longest_line_is_57_and_passes_check():
    body = payload(150, 3, paused=True, board={"running": 1}, last_finished={"status": "failed"})
    line = sb.build_line(body, NOW)
    assert line == "S running=1 paused=1 failed=1 daemon=1 blocked=1 count=99\n"
    assert len(line) - 1 == 57 <= conftest.LINE_MAX
    conftest.assert_protocol_line(line)


@pytest.mark.parametrize("bad", [
    "S running=0 paused=0 failed=0 daemon=1 blocked=0\n",            # the release 2 five-field line
    "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=07\n",
    "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=100\n",
    "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=-1\n",
    "S running=0 paused=0 failed=0 daemon=1 count=0 blocked=0\n",    # wrong order
    "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0",      # no newline
])
def test_r3_c28_conftest_rejects_non_six_field_lines(bad):
    with pytest.raises(AssertionError):
        conftest.assert_protocol_line(bad)


def test_r3_c28_wrapper_still_sees_every_line():
    before = len(conftest.checked_lines)
    sb.build_line(payload(3, 0), NOW)
    assert len(conftest.checked_lines) == before + 1
    assert conftest.checked_lines[-1].endswith(" count=3\n")


# ---- criterion 29: SerialLink.read_acks() ----------------------------------------------------------------

class BoardPort:
    """Fake serial.Serial whose board side has sent `rx` bytes. Feed more with `send`."""

    def __init__(self, rx=b"", read_error=None, on_write=None):
        self.rx = bytearray(rx)
        self.read_error = read_error
        self.on_write = on_write
        self.reads = []      # the n of every read() call
        self.events = []
        self.closed = False

    @property
    def in_waiting(self):
        return len(self.rx)

    def send(self, data):
        self.rx += data

    def open(self):
        pass

    def write(self, data):
        self.events.append(("write", data))
        if self.on_write:
            self.on_write(self)
        return len(data)

    def read(self, n):
        assert n <= len(self.rx), f"read({n}) would block: only {len(self.rx)} waiting"
        self.reads.append(n)
        if self.read_error:
            raise self.read_error
        data, self.rx = bytes(self.rx[:n]), self.rx[n:]
        return data

    def close(self):
        self.closed = True


def link_with(port: BoardPort) -> sb.SerialLink:
    link = sb.SerialLink("COM5", lambda: port)
    assert link.send("S \n")  # opens the port
    return link


def test_r3_c29_ack_lines_among_log_lines_and_split_reads():
    port = BoardPort(b"I (5) status-light: ack taken\r\nACK count=18\r\nACK cou")
    link = link_with(port)
    assert link.read_acks() == [18]
    port.send(b"nt=3\n")
    assert link.read_acks() == [3]
    assert link.read_acks() == []


@pytest.mark.parametrize("data", [b"xACK count=4\n", b"ACK count=100\n", b"I (1) x: ACK count=4\n",
                                  b"ACK count=07\n", b"ACK count=4 \n", b"ack count=4\n", b"ACK count=\n"])
def test_r3_c29_only_whole_ack_lines_count(data):
    assert link_with(BoardPort(data)).read_acks() == []


def test_r3_c29_several_acks_in_one_read():
    assert link_with(BoardPort(b"ACK count=1\nACK count=0\r\nACK count=99\n")).read_acks() == [1, 0, 99]


def test_r3_c29_nothing_waiting_calls_no_read():
    port = BoardPort()
    link = link_with(port)
    assert link.read_acks() == []
    assert port.reads == []


def test_r3_c29_no_port_open_reads_nothing():
    assert sb.SerialLink("COM5", lambda: BoardPort()).read_acks() == []


def test_r3_c29_overlong_partial_line_is_dropped():
    port = BoardPort(b"y" * 300)
    link = link_with(port)
    assert link.read_acks() == []
    # the rest of that over-long line ends in something that looks like an ack: still dropped
    port.send(b"ACK count=4\nACK count=5\n")
    assert link.read_acks() == [5]


def test_r3_c29_overlong_line_across_reads_is_dropped():
    port = BoardPort(b"z" * 200)
    link = link_with(port)
    assert link.read_acks() == []
    port.send(b"z" * 100)
    assert link.read_acks() == []
    port.send(b"ACK count=4\n")
    assert link.read_acks() == []
    port.send(b"ACK count=6\n")
    assert link.read_acks() == [6]


def test_r3_c29_partial_line_up_to_256_is_kept():
    port = BoardPort()
    link = link_with(port)
    port.send(b"ACK count=8")  # 11 bytes buffered, well under the limit
    assert link.read_acks() == []
    port.send(b"\n")
    assert link.read_acks() == [8]


def test_r3_c29_read_error_closes_port_without_raising():
    port = BoardPort(b"ACK count=4\n", read_error=serial.SerialException("ClearCommError failed"))
    link = link_with(port)
    assert link.read_acks() == []
    assert port.closed and link.ser is None


def test_r3_c29_in_waiting_error_closes_port_without_raising():
    class Gone(BoardPort):
        @property
        def in_waiting(self):
            raise OSError("device unplugged")

    port = Gone()
    link = link_with(port)
    assert link.read_acks() == []
    assert port.closed and link.ser is None


# ---- criterion 30: run() logs the board's acknowledge ------------------------------------------------

def test_r3_c30_run_logs_ack_after_the_line_is_written(monkeypatch):
    port = BoardPort(b"ACK count=7\n")
    events = port.events
    monkeypatch.setattr(sb, "log", lambda msg: events.append(("log", msg)))
    code = sb.run("COM5", lambda: payload(7, 0), serial_factory=lambda: port, sleep=lambda s: None,
                  now=lambda: NOW, max_polls=1)
    assert code == 0
    writes = [i for i, e in enumerate(events) if e[0] == "write"]
    acks = [i for i, e in enumerate(events) if e == ("log", "board acknowledged count=7")]
    assert len(writes) == 1 and len(acks) == 1 and writes[0] < acks[0]
    assert port.reads == [12]


def test_r3_c30_run_logs_to_stderr(capsys):
    port = BoardPort(b"I (9) status-light: ack taken\r\nACK count=7\r\n")
    sb.run("COM5", lambda: payload(7, 0), serial_factory=lambda: port, sleep=lambda s: None,
           now=lambda: NOW, max_polls=1)
    assert "status_bridge: board acknowledged count=7\n" in capsys.readouterr().err


def test_r3_c30_ack_arriving_between_polls(capsys):
    port = BoardPort()
    polls = []

    def sleep(_):
        polls.append(1)
        if len(polls) == 2:
            port.send(b"ACK count=3\n")  # pressed during the second wait

    sb.run("COM5", lambda: payload(3, 0), serial_factory=lambda: port, sleep=sleep, now=lambda: NOW,
           max_polls=4)
    err = capsys.readouterr().err
    assert err.count("board acknowledged count=3") == 1
    assert all(n > 0 for n in port.reads)  # never a read with nothing waiting


def test_r3_c30_dry_run_never_opens_or_reads():
    def factory():
        raise AssertionError("dry run opened a port")

    out = io.StringIO()
    code = sb.run(None, lambda: payload(2, 1), dry_run=True, serial_factory=factory, sleep=lambda s: None,
                  now=lambda: NOW, max_polls=2, out=out)
    assert code == 0
    assert out.getvalue() == "S running=0 paused=0 failed=0 daemon=1 blocked=1 count=3\n" * 2


# ---- criterion 6: the release 2 docs test is unmodified ---------------------------------------------------

def test_r3_c06_release_2_docs_test_unmodified():
    rel = (PROJECT / "tools/tests/test_r2_docs.py").relative_to(PROJECT.parents[2]).as_posix()
    try:
        diff = subprocess.run(["git", "diff", "de0182f", "--", rel], cwd=PROJECT.parents[2], capture_output=True,
                              text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("release 2 commit not available")
    assert diff == ""


# ---- criteria 31-32: README, board.h and WIRING.md ----------------------------------------------------------

README = (PROJECT / "README.md").read_text(encoding="utf-8")


def section(heading: str) -> str:
    return README.split(heading, 1)[1].split("\n#", 1)[0]


def test_r3_c31_colour_table_row_3():
    table = section("## What the colours mean")
    rows = [ln for ln in table.splitlines() if ln.startswith("|") and not ln.startswith("|--")][1:]
    assert len(rows) == 7
    assert "(30,0,30)" in rows[2] and "QUIET" in rows[2]
    assert "count" in rows[2].lower() and "(120,0,120)" in rows[2]


def test_r3_c31_counting_section():
    text = re.sub(r"\s+", " ", section("### Counting the magenta blinks"))
    for phrase in ("one flash per", "9 or more", "gh auth login", "BOOT", "download mode", "rises"):
        assert phrase in text, phrase
    assert "unshipped" in text and "failed" in text


def test_r3_c31_protocol_dependency_and_status():
    assert "S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1> count=<0..99>" in \
        section("### The line protocol")
    flat = re.sub(r"\s+", " ", README)
    assert "Releases 2 and 3 ship together" in flat and "gh auth login" in flat
    status = re.sub(r"\s+", " ", README.split("**Status:**", 1)[1].split("\n\n", 1)[0])
    assert "release 3" in status.lower() and "builds and passes the PC tests" in status
    assert "not been seen on a board" in status


def test_r3_c32_boot_pin_in_board_h_and_wiring():
    board = (PROJECT / "src/board.h").read_text(encoding="utf-8")
    assert re.search(r"#define BOARD_BOOT_BUTTON_GPIO 0\b", board)
    wiring = (PROJECT / "hardware/WIRING.md").read_text(encoding="utf-8")
    assert re.search(r"^\| BOOT button \| 0 \|", wiring, re.M)
    checks = section("## Check on the board")
    for b in ("B11", "B12", "B13", "B14", "B15"):
        assert f"**{b}.**" in checks, b
