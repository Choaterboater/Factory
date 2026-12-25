"""Criteria 3-8 and 20: dry-run output on the snapshot and the grouping rules."""

from __future__ import annotations

import pytest

from conftest import SNAPSHOT, kv_without, make_db
from factory_nudge import cli
from factory_nudge.rules import fingerprint, first_line, fmt_age, hint

EXPECTED_1412 = """\
== 18 builds unshipped [0933c83dbdab] ==
pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)
Fix: run gh auth login
Oldest: 6d ago
Keys: internal/add-factory-sync-merge, internal/bluetooth-battery-report-windows, internal/factory-ship-audit, internal/factory-ship-root-code, internal/factory-status-light (+13 more)

== GitHub signed out [github-auth] ==
- The token in default is invalid.
Fix: run gh auth login
Since: 6d ago

"""

STALE_TAIL = """\
== Factory daemon silent [daemon-stale] ==
Last heartbeat: 15m ago
Fix: restart the factory daemon

"""


def dry(capsys, db, now, *extra) -> str:
    code = cli.main(["--db", str(db), "--once", "--dry-run", "--now", now, *extra])
    assert code == 0
    return capsys.readouterr().out


def test_dry_run_snapshot_exact(tmp_path, capsys, snapshot_db):
    state = tmp_path / "s.json"
    code = cli.main(["--db", str(snapshot_db), "--state", str(state), "--once", "--dry-run",
                     "--now", "2026-12-25T14:12:42+00:00"])
    assert code == 0
    assert capsys.readouterr().out == EXPECTED_1412
    assert not state.exists()


def test_dry_run_via_subprocess(tmp_path, snapshot_db):
    import subprocess
    import sys

    state = tmp_path / "s.json"
    p = subprocess.run(
        [sys.executable, "-m", "factory_nudge", "--db", str(snapshot_db), "--state", str(state),
         "--once", "--dry-run", "--now", "2026-12-25T14:12:42+00:00"],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert p.returncode == 0, p.stderr
    assert p.stdout.replace("\r\n", "\n") == EXPECTED_1412
    assert not state.exists()


def test_github_threshold_edge(capsys, snapshot_db):
    assert dry(capsys, snapshot_db, "2026-12-19T00:53:37+00:00") == ""
    out = dry(capsys, snapshot_db, "2026-12-19T00:53:38+00:00")
    assert out == ("== GitHub signed out [github-auth] ==\n- The token in default is invalid.\n"
                   "Fix: run gh auth login\nSince: 30m ago\n\n")


def test_build_threshold_edge(capsys, snapshot_db):
    assert "unshipped" not in dry(capsys, snapshot_db, "2026-12-19T03:57:55+00:00")
    out = dry(capsys, snapshot_db, "2026-12-19T03:57:56+00:00")
    assert "== 1 build unshipped [0933c83dbdab] ==" in out
    assert "Keys: internal/nes-pad-usb\n" in out


def test_heartbeat_edges(capsys, snapshot_db, tmp_path):
    assert "daemon-stale" not in dry(capsys, snapshot_db, "2026-12-25T14:20:02+00:00")
    assert dry(capsys, snapshot_db, "2026-12-25T14:20:03+00:00").endswith(STALE_TAIL)
    no_beat = make_db(tmp_path, kv=kv_without("daemon:heartbeat"), name="nobeat.db")
    for now in ("2026-12-25T14:20:03+00:00", "2027-06-01T00:00:00+00:00", "2026-12-19T00:00:00+00:00"):
        assert "daemon-stale" not in dry(capsys, no_beat, now)


@pytest.mark.parametrize("now", ["2026-12-10T05:00:00+00:00", "2026-12-19T03:00:00+00:00",
                                 "2026-12-25T14:12:42+00:00", "2027-03-01T00:00:00+00:00"])
def test_retried_builds_never_alert(capsys, snapshot_db, now):
    out = dry(capsys, snapshot_db, now)
    assert " fail " not in out and "build fail" not in out and "build error" not in out
    assert "builds error" not in out and "builds fail" not in out


def test_pass_row_drops_key(capsys, tmp_path):
    rows = SNAPSHOT["builds"] + [{"id": 27, "key": "internal/registry-audit", "status": "pass",
                                  "error": "", "finished_at": "2026-12-25T14:00:00+00:00"}]
    out = dry(capsys, make_db(tmp_path, builds=rows), "2026-12-25T14:12:42+00:00")
    assert "== 17 builds unshipped [0933c83dbdab] ==" in out


def test_running_row_hides_older_unshipped(capsys, tmp_path):
    rows = SNAPSHOT["builds"] + [{"id": 27, "key": "internal/registry-audit", "status": "running",
                                  "error": "", "started_at": "2026-12-25T14:00:00+00:00",
                                  "finished_at": None}]
    out = dry(capsys, make_db(tmp_path, builds=rows), "2026-12-25T14:12:42+00:00")
    assert "== 17 builds unshipped" in out
    assert "internal/registry-audit" not in out


def test_status_split_and_hints(capsys, tmp_path):
    t = "2026-12-24T00:00:00+00:00"
    rows = SNAPSHOT["builds"] + [
        {"id": 30, "key": "x/fail", "status": "fail", "error": "checks still failing after 3 fix round(s)", "finished_at": t},
        {"id": 31, "key": "x/interrupted", "status": "error", "error": "interrupted: the factory service stopped", "finished_at": t},
        {"id": 32, "key": "x/empty", "status": "error", "error": "", "finished_at": t},
        {"id": 33, "key": "x/unshipped-same", "status": "unshipped", "error": "checks still failing after 3 fix round(s)", "finished_at": t},
    ]
    out = dry(capsys, make_db(tmp_path, builds=rows), "2026-12-25T14:12:42+00:00")
    blocks = [b for b in out.split("\n\n") if b]
    by_title = {}
    for b in blocks:
        lines = b.splitlines()
        by_title.setdefault(lines[0].split(" [")[0], []).append(lines[1:])
    assert len(by_title["== 1 build error"]) == 2
    interrupted, empty = sorted(by_title["== 1 build error"], key=lambda ls: ls[0] != "interrupted: the factory service stopped")
    assert interrupted[1] == "Fix: restart the factory daemon"
    assert empty[0] == "(no error text)"
    assert not any(line.startswith("Fix:") for line in empty)
    assert by_title["== 1 build fail"][0][1] == "Fix: open the build's REVIEW.md / FIXES.md"
    assert by_title["== 1 build fail"][0][-1] == "Keys: x/fail"
    unshipped_same = [b for b in by_title["== 1 build unshipped"]]
    assert unshipped_same[0][-1] == "Keys: x/unshipped-same"
    # order: error groups, fail, unshipped groups, then github-auth
    titles = [b.splitlines()[0] for b in blocks]
    assert titles[-1] == "== GitHub signed out [github-auth] =="
    assert [t.split()[3] for t in titles[:-1]] == sorted(t.split()[3] for t in titles[:-1])


def test_fingerprints_stable():
    a = "pr create failed:   HTTP 401: x\nline two"
    b = "  pr create failed: HTTP 401: x  \nsomething else entirely"
    assert fingerprint("unshipped", first_line(a)) == fingerprint("unshipped", first_line(b))
    assert fingerprint("unshipped", first_line("HTTP 401")) != fingerprint("unshipped", first_line("HTTP 403"))
    assert fingerprint("fail", first_line(a)) != fingerprint("unshipped", first_line(a))
    err = SNAPSHOT["builds"][7]["error"]
    assert fingerprint("unshipped", first_line(err)) == "0933c83dbdab"


def test_helpers():
    assert first_line("") == first_line(None) == "(no error text)"
    assert first_line("   \nsecond") == "(no error text)"
    assert hint("first\nTry authenticating with:  gh auth login") == "run gh auth login"
    assert hint("nothing known") is None
    assert [fmt_age(s) for s in (0, 59, 60, 3599, 3600, 86399, 86400, 6 * 86400 + 5)] == \
        ["0m", "0m", "1m", "59m", "1h", "23h", "1d", "6d"]


def test_signed_in_event_clears_since(capsys, tmp_path):
    events = SNAPSHOT["events"] + [{"id": 233, "ts": "2026-12-20T00:00:00+00:00", "level": "info",
                                    "kind": "ship", "message": "GitHub is signed in again"}]
    # kv still says ok=false, so since falls back to github:auth.checked (13:55:53)
    db = make_db(tmp_path, events=events)
    assert "github-auth" not in dry(capsys, db, "2026-12-25T14:25:53+00:00")
    assert "Since: 30m ago" in dry(capsys, db, "2026-12-25T14:25:54+00:00")


def test_precedence(capsys, tmp_path, monkeypatch):
    empty = make_db(tmp_path, builds=[], kv=[], events=[], name="empty.db")
    full = make_db(tmp_path, name="full.db")
    missing = tmp_path / "missing.db"
    (tmp_path / "nudge.toml").write_text(f'[nudge]\ndb = "{missing.as_posix()}"\n', encoding="utf-8")
    now = "2026-12-25T14:12:42+00:00"
    # TOML only: missing DB -> exit 1
    assert cli.main(["--once", "--dry-run", "--now", now]) == 1
    capsys.readouterr()
    # env beats TOML
    monkeypatch.setenv("FACTORY_DB", str(full))
    assert "18 builds unshipped" in _dry_noflag(capsys, now)
    # CLI beats env
    assert dry(capsys, empty, now) == ""
    # --threshold 60
    assert dry(capsys, full, "2026-12-19T00:53:38+00:00", "--threshold", "60") == ""


def _dry_noflag(capsys, now):
    assert cli.main(["--once", "--dry-run", "--now", now]) == 0
    return capsys.readouterr().out
