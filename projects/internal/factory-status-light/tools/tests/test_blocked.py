"""Release 2: the "needs you" field, blocked=<0|1> (SPEC.md criteria 15-20).

The mocked /api/status is a fixture file whose keys are locked to the real endpoint's keys by
tests/test_web.py at the repository root, so this mock cannot drift from what the dashboard sends.
"""
from __future__ import annotations

import copy
import itertools
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_bridge as sb  # noqa: E402
import conftest  # noqa: E402
from test_acceptance_cli import FakeDashboard, run_bridge  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "api_status_blocked.json"
NOW = datetime(2026, 12, 19, 14, 31, 0, tzinfo=timezone.utc)
BLOCKED_LINE = "S running=1 paused=0 failed=0 daemon=1 blocked=1 count=10\n"  # r3: unshipped 9 + failed_builds 1


def fixture(now: datetime = NOW) -> dict:
    """The fixture with a heartbeat 10 s before `now`, so the daemon reads as alive."""
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["heartbeat"] = (now - timedelta(seconds=10)).isoformat()
    return payload


def blocked(payload) -> str:
    line = sb.build_line(payload, NOW)
    return next(w for w in line.split() if w.startswith("blocked="))  # release 3 added count= after it


def with_fields(github="KEEP", unshipped="KEEP") -> dict:
    """The fixture with `github` / `unshipped` replaced; the string "DROP" removes the key. Release 3:
    `failed_builds` is set to 0 so only these two fields decide blocked (test_count_ack.py covers it)."""
    payload = fixture()
    payload["failed_builds"] = 0
    for key, value in (("github", github), ("unshipped", unshipped)):
        if value == "DROP":
            del payload[key]
        elif value != "KEEP":
            payload[key] = copy.deepcopy(value)
    return payload


# ---- criterion 15: the fixture gives the exact blocked line ------------------------------------------

def test_r2_c15_fixture_shape():
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert raw["github"]["ok"] is False and isinstance(raw["github"]["checked"], str)
    assert set(raw["github"]) == {"ok", "checked"}
    assert raw["unshipped"] == 9
    assert raw["board"]["running"] == 1


def test_r2_c15_fixture_gives_exact_blocked_line():
    assert sb.build_line(fixture(), NOW) == BLOCKED_LINE


# ---- criterion 16: either half on its own blocks ---------------------------------------------------------

@pytest.mark.parametrize("github, unshipped", [
    ({"ok": False, "checked": "2026-12-19T14:30:56+00:00"}, 0),
    ({"ok": True, "checked": "2026-12-19T14:30:56+00:00"}, 1),
    ({"ok": False, "checked": None}, "DROP"),  # signed out, older dashboard without the count
    ("DROP", 2),                                # count, but the login has not been checked yet
])
def test_r2_c16_each_half_alone_gives_blocked_1(github, unshipped):
    assert blocked(with_fields(github, unshipped)) == "blocked=1"


# ---- criterion 17: unknown or malformed values do not block ---------------------------------------------

OK_GITHUB = {"ok": True, "checked": "2026-12-19T14:30:56+00:00"}


@pytest.mark.parametrize("github, unshipped", [
    (OK_GITHUB, 0),
    ("DROP", 0),
    (None, 0),
    ({}, 0),
    ({"ok": None, "checked": None}, 0),
    ({"ok": "false", "checked": None}, 0),
    ({"ok": 0, "checked": None}, 0),
    ("bad", 0),
    ([{"ok": False}], 0),
    (OK_GITHUB, "DROP"),
    (OK_GITHUB, -3),
    (OK_GITHUB, True),
    (OK_GITHUB, "9"),
    (OK_GITHUB, None),
    (OK_GITHUB, [1]),
    ({"ok": True, "checked": None}, 0.5),  # release 3: only an int counts (it was "any positive number")
])
def test_r2_c17_not_blocked(github, unshipped):
    assert blocked(with_fields(github, unshipped)) == "blocked=0"


def test_r2_c17_blocked_does_not_change_other_fields():
    for github, unshipped in [({"ok": False}, 0), (OK_GITHUB, 4), (OK_GITHUB, 0)]:
        words = sb.build_line(with_fields(github, unshipped), NOW).split()
        assert words[:5] == ["S", "running=1", "paused=0", "failed=0", "daemon=1"]


def test_r2_daemon_down_still_reported_alongside_blocked():
    payload = fixture()
    payload["heartbeat"] = (NOW - timedelta(seconds=300)).isoformat()
    assert sb.build_line(payload, NOW) == "S running=1 paused=0 failed=0 daemon=0 blocked=1 count=10\n"


# ---- criterion 18: the first release's idle payload -------------------------------------------------------

def test_r2_c18_idle_payload_exact_line():
    payload = {"paused": False, "heartbeat": (NOW - timedelta(seconds=10)).isoformat(), "agents": [],
               "board": {"running": 0, "failed": 7}}
    assert sb.build_line(payload, NOW) == "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"


# ---- criterion 19: every line is a valid 5-field line (conftest checks all tests; this covers all 32
# combinations, including the longest line) ----------------------------------------------------------------

@pytest.mark.parametrize("bits", list(itertools.product((0, 1), repeat=5)))
def test_r2_c19_every_combination_is_a_valid_line(bits):
    running, paused, failed, daemon, block = bits
    payload = {"paused": bool(paused), "agents": [], "board": {"running": running},
               "heartbeat": (NOW - timedelta(seconds=10 if daemon else 600)).isoformat(),
               "github": {"ok": not block, "checked": None}, "unshipped": 0}
    if failed:
        payload["last_finished"] = {"status": "failed"}
    line = sb.build_line(payload, NOW)
    conftest.assert_protocol_line(line)
    assert line == (f"S running={running} paused={paused} failed={failed} daemon={daemon} "
                    f"blocked={block} count=0\n")


def test_r2_c19_longest_line_is_48_characters():
    payload = fixture()
    payload.update(paused=True, last_finished={"status": "failed"})
    line = sb.build_line(payload, NOW)
    assert line == "S running=1 paused=1 failed=1 daemon=1 blocked=1 count=10\n"
    assert len(line) - 1 == 57 <= conftest.LINE_MAX  # release 3: 48 + " count=10"


def test_r2_c19_conftest_wrapper_sees_lines():
    before = len(conftest.checked_lines)
    sb.build_line(fixture(), NOW)
    assert len(conftest.checked_lines) == before + 1
    with pytest.raises(AssertionError):
        conftest.assert_protocol_line("S running=1 paused=0 failed=0 daemon=1\n")  # the old 4-field line


# ---- criterion 20: the CLI against a fake dashboard serving the fixture ----------------------------------

def test_r2_c20_cli_once_dry_run_prints_blocked_line():
    body = json.dumps(fixture(datetime.now(timezone.utc))).encode()
    dash = FakeDashboard(body)
    try:
        r = run_bridge("--once", "--dry-run", "--url", dash.url)
    finally:
        dash.close()
    assert r.returncode == 0, r.stderr
    assert r.stdout == BLOCKED_LINE
