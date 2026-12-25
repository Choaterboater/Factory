"""Criteria 9-15: read-only proof, re-alert rule, resolve, publish failure, corrupt and atomic state."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta
from functools import partial

import pytest

from conftest import SNAPSHOT, FakePublisher, kv_without, make_db
from factory_nudge import cli, db, state
from factory_nudge.poll import poll
from factory_nudge.rules import Settings, parse_ts

T1412 = parse_ts("2026-12-25T14:12:42+00:00")
FP401 = "0933c83dbdab"


def run(dbpath, pub, now, state_path, settings=None):
    return poll(partial(db.read, dbpath), pub, now, settings or Settings(), state_path)


def sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def counts(path) -> tuple:
    conn = sqlite3.connect(path)
    try:
        return tuple(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("builds", "kv", "events"))
    finally:
        conn.close()


def test_read_only_proof(tmp_path, snapshot_db):
    writer = sqlite3.connect(snapshot_db)
    writer.execute("BEGIN")
    writer.execute("SELECT COUNT(*) FROM builds").fetchone()
    before_sha, before_counts = sha(snapshot_db), counts(snapshot_db)
    pub = FakePublisher()
    result = run(snapshot_db, pub, T1412, tmp_path / "s.json")
    assert result.ok and len(pub.calls) == 2
    assert sha(snapshot_db) == before_sha
    assert counts(snapshot_db) == before_counts
    ro = db.connect_ro(snapshot_db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            ro.execute("INSERT INTO kv VALUES ('x','1','t')")
    finally:
        ro.close()
    writer.rollback()
    writer.close()
    os.remove(snapshot_db)
    assert not snapshot_db.exists()


def test_no_repeat_and_reminder(tmp_path):
    dbp = make_db(tmp_path, kv=kv_without("daemon:heartbeat"))
    st = tmp_path / "s.json"
    pub = FakePublisher()
    run(dbp, pub, T1412, st)
    assert len(pub.calls) == 2
    run(dbp, pub, T1412 + timedelta(minutes=5), st)
    assert len(pub.calls) == 2
    snapshot_state = st.read_text()
    run(dbp, pub, parse_ts("2026-12-26T14:12:42+00:00"), st)
    assert len(pub.calls) == 4
    assert {c["fingerprint"] for c in pub.calls[2:]} == {FP401, "github-auth"}

    st.write_text(snapshot_state)
    pub2 = FakePublisher()
    run(dbp, pub2, parse_ts("2026-12-26T14:12:42+00:00"), st, Settings(remind_after=timedelta(0)))
    assert pub2.calls == []


def test_count_change_gap_table(tmp_path):
    t0 = parse_ts("2026-12-25T10:00:00+00:00")
    st = tmp_path / "s.json"
    pub = FakePublisher()
    err = "pr create failed: something"
    done = (t0 - timedelta(hours=2)).isoformat()

    def rows(n):
        return [{"id": i + 1, "key": f"p/k{i}", "status": "unshipped", "error": err, "finished_at": done}
                for i in range(n)]

    table = [(0, 1, True), (10, 2, False), (59, 3, False), (60, 3, True), (70, 3, False)]
    for i, (minutes, n, sends) in enumerate(table):
        dbp = make_db(tmp_path, builds=rows(n), kv=[], events=[], name=f"g{i}.db")
        before = len(pub.calls)
        run(dbp, pub, t0 + timedelta(minutes=minutes), st)
        assert (len(pub.calls) > before) is sends, (minutes, n)
        if minutes in (10, 59):
            assert json.loads(st.read_text())["alerts"][pub.calls[0]["fingerprint"]]["count"] == 1
    assert pub.titles == ["1 build unshipped", "3 builds unshipped"]
    entry = next(iter(json.loads(st.read_text())["alerts"].values()))
    assert entry["count"] == 3
    assert entry["first_sent"] == t0.isoformat()
    assert entry["last_sent"] == (t0 + timedelta(minutes=60)).isoformat()


def test_error_change_resolves_old_group(tmp_path, snapshot_db):
    st = tmp_path / "s.json"
    run(snapshot_db, FakePublisher(), T1412, st)
    assert FP401 in json.loads(st.read_text())["alerts"]

    rows = [{**b, "error": "pr create failed: HTTP 502: Bad gateway"} if b["status"] == "unshipped" else b
            for b in SNAPSHOT["builds"]]
    dbp = make_db(tmp_path, builds=rows, name="changed.db")
    pub = FakePublisher()
    run(dbp, pub, T1412 + timedelta(minutes=5), st)
    resolved = [c for c in pub.calls if c["fingerprint"] == FP401]
    assert resolved == [{"fingerprint": FP401, "title": "Resolved: 18 builds unshipped",
                         "body": "No longer seen.", "priority": 2, "tags": ["white_check_mark"]}]
    new = [c for c in pub.calls if c["title"] == "18 builds unshipped"]
    assert len(new) == 1 and new[0]["priority"] == 4 and new[0]["tags"] == ["warning"]
    assert FP401 not in json.loads(st.read_text())["alerts"]

    ok_kv = kv_without("github:auth") + [{"key": "github:auth", "updated_at": "2026-12-25T14:20:00+00:00",
                                         "value": json.dumps({"ok": True, "detail": "", "checked": "2026-12-25T14:20:00+00:00"})}]
    dbp2 = make_db(tmp_path, builds=rows, kv=ok_kv, name="ok.db")
    pub2 = FakePublisher()
    run(dbp2, pub2, T1412 + timedelta(minutes=7), st)  # heartbeat still fresh
    assert pub2.titles == ["Resolved: GitHub signed out"]
    assert "github-auth" not in json.loads(st.read_text())["alerts"]


def test_publish_failure(tmp_path, snapshot_db):
    st = tmp_path / "s.json"
    pub = FakePublisher(fail={"github-auth"})
    result = run(snapshot_db, pub, T1412, st)
    assert not result.ok and [fp for fp, _ in result.failed] == ["github-auth"]
    alerts = json.loads(st.read_text())["alerts"]
    assert FP401 in alerts and "github-auth" not in alerts

    healthy = FakePublisher()
    run(snapshot_db, healthy, T1412 + timedelta(minutes=5), st)
    assert [c["fingerprint"] for c in healthy.calls] == ["github-auth"]


def test_publish_failure_exits_1(tmp_path, snapshot_db, monkeypatch, capsys):
    st = tmp_path / "s.json"
    pub = FakePublisher(fail={"github-auth"})
    monkeypatch.setattr(cli, "make_publisher", lambda cfg, dry_run: pub)
    code = cli.main(["--db", str(snapshot_db), "--state", str(st), "--once", "--now", T1412.isoformat()])
    assert code == 1
    assert "github-auth" in capsys.readouterr().err
    assert [c["fingerprint"] for c in pub.calls] == [FP401]


def test_failed_update_leaves_entry_unchanged(tmp_path, snapshot_db):
    st = tmp_path / "s.json"
    run(snapshot_db, FakePublisher(), T1412, st)
    before = json.loads(st.read_text())["alerts"][FP401]
    later = T1412 + timedelta(days=2)
    run(snapshot_db, FakePublisher(fail={FP401}), later, st)
    assert json.loads(st.read_text())["alerts"][FP401] == before


def test_corrupt_state(tmp_path, snapshot_db, capsys):
    st = tmp_path / "s.json"
    st.write_text("{not json")
    pub = FakePublisher()
    run(snapshot_db, pub, T1412, st)
    assert len(pub.calls) == 2
    err_lines = [line for line in capsys.readouterr().err.splitlines() if line]
    assert len(err_lines) == 1 and "state" in err_lines[0]
    assert set(json.loads(st.read_text())["alerts"]) == {FP401, "github-auth"}


def test_corrupt_state_repaired_even_when_quiet(tmp_path, capsys):
    dbp = make_db(tmp_path, builds=[], kv=[], events=[])
    st = tmp_path / "s.json"
    st.write_text('{"version": 1, "alerts": []}')
    run(dbp, FakePublisher(), T1412, st)
    assert json.loads(st.read_text()) == {"version": 1, "alerts": {}}
    assert capsys.readouterr().err.count("\n") == 1


def test_atomic_write(tmp_path, monkeypatch):
    st = tmp_path / "sub" / "s.json"
    state.save(st, {"a": {"title": "t", "count": 1, "keys": [], "first_sent": "x", "last_sent": "x"}})
    original = st.read_text()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        state.save(st, {})
    assert st.read_text() == original
    assert sorted(p.name for p in st.parent.iterdir()) == ["s.json"]  # temp file cleaned up


def test_missing_db_once_exits_1(tmp_path, capsys):
    code = cli.main(["--db", str(tmp_path / "nope.db"), "--once", "--dry-run"])
    assert code == 1
    assert "cannot read" in capsys.readouterr().err
    assert not (tmp_path / "nope.db").exists()


def test_state_default_folder_created(tmp_path, snapshot_db):
    st = tmp_path / "deep" / "er" / "state.json"
    run(snapshot_db, FakePublisher(), T1412, st)
    assert st.exists()


def test_now_type():
    assert isinstance(T1412, datetime) and T1412.utcoffset() == timedelta(0)
