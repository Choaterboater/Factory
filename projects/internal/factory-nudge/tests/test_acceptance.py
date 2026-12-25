"""Sentinel acceptance tests: one or more per SPEC.md criterion, written independently of the builder.

CLI criteria run the real `python -m factory_nudge` in a subprocess (clean env, empty cwd).
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import SNAPSHOT, FakePublisher, kv_without, make_db
from factory_nudge import cli, db, rules, state
from factory_nudge import poll as poll_mod
from factory_nudge.db import Snapshot
from factory_nudge.publish import MqttPublisher, NtfyPublisher
from factory_nudge.rules import Settings, parse_ts

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REPO = PROJECT.parents[2]
NOW = "2026-12-25T14:12:42+00:00"
FP401 = "0933c83dbdab"


def run_cli(*args, cwd, env_extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ("FACTORY_DB", "NUDGE_NTFY_TOKEN", "NUDGE_MQTT_PASSWORD")}
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "factory_nudge", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def dry(dbp, now, *extra, cwd):
    return run_cli("--db", str(dbp), "--once", "--dry-run", "--now", now, *extra, cwd=cwd)


def blocks(out: str) -> list[str]:
    return [b for b in out.split("\n\n") if b.strip()]


def poll_once(dbp, pub, now, state_path, **kw):
    return poll_mod.poll(lambda: db.read(dbp), pub, parse_ts(now), Settings(**kw), state_path)


# ---- 1. fixtures pinned; (ruff/pytest exit 0 is checked by running them) ----
@pytest.mark.parametrize("name,digest", [
    ("schema.sql", "eb4fb53bc1a5de0ae7481f4a6cd6c9f7c00bebae240068d8be79926daa3a3201"),
    ("snapshot.json", "f2b907cc39b9ebd65ea3a7fc0d08a6d3e4cc516530a46ec04cc003efe2c9db48"),
])
def test_c1_fixture_sha256(name, digest):
    assert hashlib.sha256((HERE / "fixtures" / name).read_bytes()).hexdigest() == digest


# ---- 2. paho never imported on ntfy / dry-run ----
def test_c2_no_paho_import(tmp_path):
    dbp = make_db(tmp_path)
    code = (
        "import sys, factory_nudge; from factory_nudge import cli; assert 'paho' not in sys.modules\n"
        f"rc = cli.main(['--db', r'{dbp}', '--once', '--dry-run', '--now', '{NOW}'])\n"
        "from factory_nudge.publish import NtfyPublisher\n"
        "try:\n    NtfyPublisher('http://127.0.0.1:9', 't').publish('f','t','b',4,['warning'])\n"
        "except Exception: pass\n"
        "assert 'paho' not in sys.modules, 'paho imported'\nassert rc == 0\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---- 3. exact dry-run output ----
EXPECTED_3 = (
    "== 18 builds unshipped [0933c83dbdab] ==\n"
    "pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)\n"
    "Fix: run gh auth login\n"
    "Oldest: 6d ago\n"
    "Keys: internal/add-factory-sync-merge, internal/bluetooth-battery-report-windows, "
    "internal/factory-ship-audit, internal/factory-ship-root-code, internal/factory-status-light (+13 more)\n"
    "\n"
    "== GitHub signed out [github-auth] ==\n"
    "- The token in default is invalid.\n"
    "Fix: run gh auth login\n"
    "Since: 6d ago\n"
    "\n"
)


def test_c3_dry_run_exact(tmp_path):
    dbp = make_db(tmp_path)
    s = tmp_path / "s.json"
    r = dry(dbp, NOW, "--state", str(s), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stdout == EXPECTED_3
    assert not s.exists()


# ---- 4. threshold edges ----
def test_c4_threshold_edges(tmp_path):
    dbp = make_db(tmp_path)
    assert dry(dbp, "2026-12-19T00:53:37+00:00", cwd=tmp_path).stdout == ""
    out = dry(dbp, "2026-12-19T00:53:38+00:00", cwd=tmp_path).stdout
    assert blocks(out) == ["== GitHub signed out [github-auth] ==\n- The token in default is invalid.\n"
                           "Fix: run gh auth login\nSince: 30m ago"]
    out = dry(dbp, "2026-12-19T03:57:55+00:00", cwd=tmp_path).stdout
    assert "build" not in out.replace("GitHub", "")
    out = dry(dbp, "2026-12-19T03:57:56+00:00", cwd=tmp_path).stdout
    assert "== 1 build unshipped [0933c83dbdab] ==" in out
    assert "Keys: internal/nes-pad-usb\n" in out


# ---- 5. heartbeat edges ----
STALE = "== Factory daemon silent [daemon-stale] ==\nLast heartbeat: 15m ago\nFix: restart the factory daemon\n\n"


def test_c5_heartbeat_edges(tmp_path):
    dbp = make_db(tmp_path)
    assert "daemon-stale" not in dry(dbp, "2026-12-25T14:20:02+00:00", cwd=tmp_path).stdout
    assert dry(dbp, "2026-12-25T14:20:03+00:00", cwd=tmp_path).stdout.endswith(STALE)
    nohb = make_db(tmp_path, kv=kv_without("daemon:heartbeat"), name="nohb.db")
    for now in ("2026-12-25T14:20:03+00:00", "2027-06-01T00:00:00+00:00", "2026-12-01T00:00:00+00:00"):
        assert "daemon-stale" not in dry(nohb, now, cwd=tmp_path).stdout


def test_c5_future_heartbeat_not_stale(tmp_path):
    kv = kv_without("daemon:heartbeat") + [
        {"key": "daemon:heartbeat", "value": '"2027-01-01T00:00:00+00:00"', "updated_at": "x"}]
    dbp = make_db(tmp_path, kv=kv)
    assert "daemon-stale" not in dry(dbp, NOW, cwd=tmp_path).stdout


# ---- 6. latest-per-key ----
@pytest.mark.parametrize("now", ["2026-12-10T06:00:00+00:00", "2026-12-19T03:00:00+00:00", NOW,
                                 "2027-02-01T00:00:00+00:00"])
def test_c6_no_fail_or_error_group(tmp_path, now):
    out = dry(make_db(tmp_path), now, cwd=tmp_path).stdout
    assert " build fail" not in out and " builds fail" not in out
    assert " build error" not in out and " builds error" not in out


def test_c6_pass_row_drops_key(tmp_path):
    builds = SNAPSHOT["builds"] + [{"id": 27, "key": "internal/registry-audit", "status": "pass",
                                    "error": "", "finished_at": "2026-12-25T14:00:00+00:00"}]
    out = dry(make_db(tmp_path, builds=builds), NOW, cwd=tmp_path).stdout
    assert out.startswith("== 17 builds unshipped [0933c83dbdab] ==\n")


def test_c6_running_row_hides_key(tmp_path):
    builds = SNAPSHOT["builds"] + [{"id": 27, "key": "internal/nes-pad-usb", "status": "running",
                                    "error": "", "started_at": NOW, "finished_at": None}]
    out = dry(make_db(tmp_path, builds=builds), "2026-12-19T03:57:56+00:00", cwd=tmp_path).stdout
    assert "unshipped" not in out


# ---- 7. status split and hints ----
def test_c7_status_split_and_hints(tmp_path):
    t = "2026-12-24T00:00:00+00:00"
    cohort = [
        {"id": 101, "key": "x/fail", "status": "fail", "error": "checks still failing after 3 fix round(s)",
         "finished_at": t},
        {"id": 102, "key": "x/int", "status": "error", "error": "interrupted: the factory service stopped",
         "finished_at": t},
        {"id": 103, "key": "x/empty", "status": "error", "error": "", "finished_at": t},
        {"id": 104, "key": "x/unsh", "status": "unshipped",
         "error": "checks still failing after 3 fix round(s)", "finished_at": t},
    ]
    out = dry(make_db(tmp_path, builds=cohort, kv=[], events=[]), NOW, cwd=tmp_path).stdout
    bs = {b.splitlines()[0]: b.splitlines()[1:] for b in blocks(out)}
    heads = sorted(bs)
    assert len(heads) == 4, out
    err = [h for h in heads if h.startswith("== 1 build error [")]
    assert len(err) == 2
    bodies = [bs[h] for h in err]
    assert any(b[0] == "interrupted: the factory service stopped" and b[1] == "Fix: restart the factory daemon"
               for b in bodies)
    empty = [b for b in bodies if b[0] == "(no error text)"]
    assert len(empty) == 1 and not any(line.startswith("Fix:") for line in empty[0])
    fail = [h for h in heads if h.startswith("== 1 build fail [")]
    assert len(fail) == 1 and bs[fail[0]][1] == "Fix: open the build's REVIEW.md / FIXES.md"
    assert bs[fail[0]][-1] == "Keys: x/fail"
    unsh = [h for h in heads if h.startswith("== 1 build unshipped [")]
    assert len(unsh) == 1 and bs[unsh[0]][-1] == "Keys: x/unsh"


# ---- 8. fingerprints ----
def test_c8_fingerprints():
    fp = lambda s, e: rules.fingerprint(s, rules.first_line(e))  # noqa: E731
    assert fp("unshipped", "a  HTTP 401\tx  \nline2") == fp("unshipped", "  a HTTP 401 x\nother")
    assert fp("unshipped", "HTTP 401") != fp("unshipped", "HTTP 403")
    err = SNAPSHOT["builds"][-1]["error"]
    assert fp("unshipped", err) == FP401
    expected = hashlib.sha1(f"unshipped\n{rules.first_line(err)}".encode()).hexdigest()[:12]
    assert expected == FP401


# ---- 9. read-only proof ----
def test_c9_read_only(tmp_path):
    dbp = make_db(tmp_path)
    writer = sqlite3.connect(dbp)
    writer.execute("SELECT count(*) FROM builds").fetchone()
    before = hashlib.sha256(dbp.read_bytes()).hexdigest()
    counts = lambda c: [c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: E731
                        for t in ("builds", "kv", "events")]
    c0 = counts(writer)
    pub = FakePublisher()
    res = poll_once(dbp, pub, NOW, tmp_path / "s.json")
    assert res.ok and len(pub.calls) == 2  # heartbeat is 7m old: not stale
    assert hashlib.sha256(dbp.read_bytes()).hexdigest() == before
    assert counts(writer) == c0
    ro = db.connect_ro(dbp)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO kv VALUES ('x','1','t')")
    ro.close()
    writer.close()
    os.remove(dbp)
    assert not dbp.exists()


# ---- 10. no repeat ----
def test_c10_no_repeat(tmp_path):
    dbp = make_db(tmp_path, kv=kv_without("daemon:heartbeat"))
    s = tmp_path / "s.json"
    pub = FakePublisher()
    poll_once(dbp, pub, NOW, s)
    assert len(pub.calls) == 2
    poll_once(dbp, pub, "2026-12-25T14:17:42+00:00", s)
    assert len(pub.calls) == 2
    saved = s.read_bytes()
    poll_once(dbp, pub, "2026-12-26T14:12:42+00:00", s)
    assert len(pub.calls) == 4
    assert {c["fingerprint"] for c in pub.calls[2:]} == {FP401, "github-auth"}
    s.write_bytes(saved)
    pub2 = FakePublisher()
    poll_once(dbp, pub2, "2026-12-26T14:12:42+00:00", s, remind_after=timedelta(0))
    assert pub2.calls == []


def test_c10_via_cli_toml_remind_off(tmp_path):
    """Same check through the real CLI: remind_after_h = 0 in TOML, ntfy to a local server."""
    srv, hits = _server(200)
    try:
        dbp = make_db(tmp_path, kv=kv_without("daemon:heartbeat"))
        cfg = tmp_path / "n.toml"
        cfg.write_text(f'[nudge]\nremind_after_h = 0\n[ntfy]\nserver = "http://127.0.0.1:{srv.server_port}"\n'
                       'topic = "t1"\n', encoding="utf-8")
        common = ("--config", str(cfg), "--db", str(dbp), "--state", str(tmp_path / "s.json"), "--once")
        assert run_cli(*common, "--now", NOW, cwd=tmp_path).returncode == 0
        assert len(hits) == 2
        assert run_cli(*common, "--now", "2026-12-26T14:12:42+00:00", cwd=tmp_path).returncode == 0
        assert len(hits) == 2
    finally:
        srv.shutdown()


# ---- 11. count change and gap ----
def _snap(n, err="pr create failed: HTTP 401: x"):
    return Snapshot(builds=[{"id": i, "key": f"k{i}", "status": "unshipped", "error": err,
                             "finished_at": "2026-12-24T00:00:00+00:00"} for i in range(n)])


def test_c11_gap_table(tmp_path):
    s = tmp_path / "s.json"
    pub = FakePublisher()
    t0 = parse_ts(NOW)
    sent = []
    for minutes, n in [(0, 1), (10, 2), (59, 3), (60, 3), (70, 3)]:
        before = len(pub.calls)
        poll_mod.poll(lambda n=n: _snap(n), pub, t0 + timedelta(minutes=minutes), Settings(), s)
        if len(pub.calls) > before:
            sent.append((minutes, pub.calls[-1]["title"]))
        if minutes in (10, 59):
            assert json.loads(s.read_text())["alerts"][rules.fingerprint(
                "unshipped", "pr create failed: HTTP 401: x")]["count"] == 1
    assert sent == [(0, "1 build unshipped"), (60, "3 builds unshipped")]
    entry = next(iter(json.loads(s.read_text())["alerts"].values()))
    assert entry["count"] == 3


# ---- 12. error change and resolve ----
def test_c12_error_change_and_resolve(tmp_path):
    s = tmp_path / "s.json"
    dbp = make_db(tmp_path, kv=kv_without("daemon:heartbeat"))
    poll_once(dbp, FakePublisher(), NOW, s)
    assert FP401 in json.loads(s.read_text())["alerts"]
    builds = [dict(b, error="pr create failed: HTTP 502 Bad Gateway") if b["status"] == "unshipped" else b
              for b in SNAPSHOT["builds"]]
    dbp2 = make_db(tmp_path, builds=builds, kv=kv_without("daemon:heartbeat"), name="g2.db")
    pub = FakePublisher()
    poll_once(dbp2, pub, "2026-12-25T14:20:00+00:00", s)
    titles = pub.titles
    assert "18 builds unshipped" in titles
    res = [c for c in pub.calls if c["title"] == "Resolved: 18 builds unshipped"]
    assert len(res) == 1
    assert res[0]["body"] == "No longer seen." and res[0]["priority"] == 2
    assert res[0]["tags"] == ["white_check_mark"] and res[0]["fingerprint"] == FP401
    alerts = json.loads(s.read_text())["alerts"]
    assert FP401 not in alerts and len(alerts) == 2

    kv = [r for r in kv_without("daemon:heartbeat") if r["key"] != "github:auth"] + [
        {"key": "github:auth", "value": json.dumps({"ok": True, "detail": "", "checked": NOW}),
         "updated_at": NOW}]
    dbp3 = make_db(tmp_path, builds=builds, kv=kv, name="g3.db")
    pub3 = FakePublisher()
    poll_once(dbp3, pub3, "2026-12-25T14:25:00+00:00", s)
    assert pub3.titles == ["Resolved: GitHub signed out"]
    assert "github-auth" not in json.loads(s.read_text())["alerts"]


# ---- 13. publish failure ----
def test_c13_publish_failure(tmp_path):
    s = tmp_path / "s.json"
    dbp = make_db(tmp_path, kv=kv_without("daemon:heartbeat"))
    pub = FakePublisher(fail={"github-auth"})
    res = poll_once(dbp, pub, NOW, s)
    assert not res.ok and [f for f, _ in res.failed] == ["github-auth"]
    alerts = json.loads(s.read_text())["alerts"]
    assert FP401 in alerts and "github-auth" not in alerts
    pub2 = FakePublisher()
    poll_once(dbp, pub2, "2026-12-25T14:17:42+00:00", s)
    assert [c["fingerprint"] for c in pub2.calls] == ["github-auth"]


def test_c13_once_exits_1_via_cli(tmp_path):
    srv, hits = _server(500)
    try:
        dbp = make_db(tmp_path)
        cfg = tmp_path / "n.toml"
        cfg.write_text(f'[ntfy]\nserver = "http://127.0.0.1:{srv.server_port}"\ntopic = "t"\n', encoding="utf-8")
        r = run_cli("--config", str(cfg), "--db", str(dbp), "--state", str(tmp_path / "s.json"), "--once",
                    "--now", NOW, cwd=tmp_path)
        assert r.returncode == 1, r.stderr
        assert len(hits) == 2  # every fingerprint still attempted
    finally:
        srv.shutdown()


def test_c13_update_failure_leaves_entry_byte_identical(tmp_path):
    s = tmp_path / "s.json"
    t0 = parse_ts(NOW)
    poll_mod.poll(lambda: _snap(1), FakePublisher(), t0, Settings(), s)
    fp = next(iter(json.loads(s.read_text())["alerts"]))
    before = json.loads(s.read_text())["alerts"][fp]
    poll_mod.poll(lambda: _snap(4), FakePublisher(fail={fp}), t0 + timedelta(hours=2), Settings(), s)
    assert json.loads(s.read_text())["alerts"][fp] == before
    poll_mod.poll(lambda: Snapshot(), FakePublisher(fail={fp}), t0 + timedelta(hours=3), Settings(), s)
    assert json.loads(s.read_text())["alerts"][fp] == before  # failed resolve keeps entry


# ---- 14. corrupt state ----
def test_c14_corrupt_state(tmp_path, capsys):
    s = tmp_path / "s.json"
    s.write_text("{not json", encoding="utf-8")
    pub = FakePublisher()
    poll_once(make_db(tmp_path), pub, NOW, s)
    assert len(pub.calls) == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "state" in err[0]
    assert json.loads(s.read_text())["version"] == 1


@pytest.mark.parametrize("junk", ["[]", '{"version": 1, "alerts": []}', "null", '{"alerts": {"a": 1}}',
                                  '{"version": 1, "alerts": {"x": {"count": 1}}}'])
def test_c14_other_bad_states_never_crash(tmp_path, junk, capsys):
    s = tmp_path / "s.json"
    s.write_text(junk, encoding="utf-8")
    pub = FakePublisher()
    poll_once(make_db(tmp_path, kv=kv_without("daemon:heartbeat")), pub, NOW, s)
    json.loads(s.read_text())


# ---- 15. atomic write ----
def test_c15_atomic_write(tmp_path, monkeypatch):
    s = tmp_path / "s.json"
    state.save(s, {"a": {"title": "t", "count": 1, "keys": [], "first_sent": NOW, "last_sent": NOW}})
    before = s.read_bytes()
    seen = {}

    def boom(src, dst):
        seen["src"], seen["dst"] = Path(src), Path(dst)
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        state.save(s, {})
    assert s.read_bytes() == before
    assert seen["src"].parent == s.parent and seen["dst"] == s
    assert not seen["src"].exists()  # temp cleaned up


# ---- 16. independent model-based state test ----
ERRS = ["pr create failed: HTTP 401", "checks still failing", "boom"]
FPS = [rules.fingerprint("unshipped", e) for e in ERRS]
GAP = timedelta(minutes=60)


class FlakyPub:
    def __init__(self):
        self.down: set[str] = set()
        self.log: list[tuple[str, str, int]] = []

    def publish(self, fp, title, body, priority, tags):
        if fp in self.down:
            raise ConnectionError(fp)
        self.log.append((fp, title, priority))


ACTIONS = st.one_of(
    st.tuples(st.just("advance"), st.integers(1, 120)),
    st.tuples(st.just("set"), st.integers(0, 2), st.integers(1, 7)),
    st.tuples(st.just("clear"), st.integers(0, 2)),
    st.tuples(st.just("down"), st.integers(0, 2)),
    st.tuples(st.just("up"), st.integers(0, 2)),
)


@settings(max_examples=400, deadline=None)
@given(st.lists(ACTIONS, min_size=1, max_size=30))
def test_c16_model(steps):
    with tempfile.TemporaryDirectory() as tmp:
        s = Path(tmp) / "s.json"
        pub = FlakyPub()
        now = parse_ts(NOW)
        counts: dict[int, int] = {}
        last_send: dict[str, tuple] = {}  # fp -> (time, count)
        for step in steps:
            if step[0] == "advance":
                now += timedelta(minutes=step[1])
            elif step[0] == "set":
                counts[step[1]] = step[2]
            elif step[0] == "clear":
                counts.pop(step[1], None)
            elif step[0] == "down":
                pub.down.add(FPS[step[1]])
            else:
                pub.down.discard(FPS[step[1]])
            snap = Snapshot(builds=[
                {"id": g * 100 + i, "key": f"g{g}/{i}", "status": "unshipped", "error": ERRS[g],
                 "finished_at": "2026-12-01T00:00:00+00:00"}
                for g, n in counts.items() for i in range(n)])
            before = json.loads(s.read_text())["alerts"] if s.exists() else {}
            mark = len(pub.log)
            poll_mod.poll(lambda snap=snap: snap, pub, now, Settings(), s)
            after = json.loads(s.read_text())["alerts"]
            new = pub.log[mark:]
            fps = [f for f, _, _ in new]
            assert len(fps) == len(set(fps)), "fingerprint sent twice in one poll"  # (d)
            for fp, title, prio in new:
                if prio == 4:
                    n = int(title.split()[0])
                    if fp in last_send:
                        t, c = last_send[fp]
                        if c != n:
                            assert now - t >= GAP  # (a)
                    last_send[fp] = (now, n)
                else:
                    last_send.pop(fp, None)
            for fp in FPS:
                if fp in pub.down:
                    assert after.get(fp) == before.get(fp)  # (c)
                if fp in after:
                    assert after[fp]["count"] == last_send[fp][1]  # (b)
                else:
                    assert fp not in last_send


# ---- 17. ntfy wire format ----
def _server(code):
    hits: list[dict] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", 0))
            hits.append({"path": self.path, "headers": dict(self.headers), "body": self.rfile.read(n)})
            self.send_response(code)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits


def test_c17_ntfy_wire(monkeypatch):
    srv, hits = _server(200)
    try:
        url = f"http://127.0.0.1:{srv.server_port}"
        body = "pr create failed: HTTP 401\nKeys: a, b — ü"
        NtfyPublisher(url, "mytopic").publish(FP401, "18 builds unshipped", body, 4, ["warning"])
        assert len(hits) == 1
        h = hits[0]
        assert h["path"] == "/mytopic" and h["body"] == body.encode("utf-8")
        assert h["headers"]["Title"] == "18 builds unshipped"
        assert h["headers"]["Priority"] == "4" and h["headers"]["Tags"] == "warning"
        assert "Authorization" not in h["headers"]
        monkeypatch.setenv("NUDGE_NTFY_TOKEN", "abc")
        NtfyPublisher(url, "mytopic").publish(FP401, "18 builds unshipped", body, 4, ["warning"])
        assert hits[1]["headers"]["Authorization"] == "Bearer abc"
    finally:
        srv.shutdown()
    srv, _ = _server(500)
    try:
        with pytest.raises(Exception):  # noqa: B017
            NtfyPublisher(f"http://127.0.0.1:{srv.server_port}", "t").publish("f", "t", "b", 4, ["warning"])
    finally:
        srv.shutdown()


def test_c17_ntfy_via_cli_server_from_toml(tmp_path):
    srv, hits = _server(200)
    try:
        cfg = tmp_path / "n.toml"
        cfg.write_text(f'[ntfy]\nserver = "http://127.0.0.1:{srv.server_port}"\ntopic = "tt"\n', encoding="utf-8")
        r = run_cli("--config", str(cfg), "--db", str(make_db(tmp_path, kv=kv_without("daemon:heartbeat"))),
                    "--state", str(tmp_path / "s.json"), "--once", "--now", NOW, cwd=tmp_path,
                    env_extra={"NUDGE_NTFY_TOKEN": "abc"})
        assert r.returncode == 0, r.stderr
        assert [h["headers"]["Title"] for h in hits] == ["18 builds unshipped", "GitHub signed out"]
        assert all(h["path"] == "/tt" and h["headers"]["Authorization"] == "Bearer abc" for h in hits)
    finally:
        srv.shutdown()


# ---- 18. MQTT wire format ----
class FakeInfo:
    rc = 0

    def wait_for_publish(self, timeout=None):
        pass

    def is_published(self):
        return True


class FakeClient:
    def __init__(self, cid):
        self.cid, self.calls, self.creds = cid, [], None

    def username_pw_set(self, u, p=None):
        self.creds = (u, p)

    def tls_set(self, *a, **k):
        pass

    def connect(self, host, port, *a, **k):
        self.conn = (host, port)
        return 0

    def loop_start(self):
        pass

    def loop_stop(self):
        pass

    def disconnect(self):
        pass

    def publish(self, topic, payload, qos=0, retain=False):
        self.calls.append((topic, payload, qos, retain))
        return FakeInfo()


def test_c18_mqtt_wire(monkeypatch):
    monkeypatch.setenv("NUDGE_MQTT_PASSWORD", "s3cret")
    made = []
    pub = MqttPublisher("broker", username="u", client_factory=lambda cid: made.append(FakeClient(cid)) or made[-1])
    pub.publish(FP401, "18 builds unshipped", "body\nx", 4, ["warning"])
    c = made[0]
    payload = json.dumps({"fingerprint": FP401, "title": "18 builds unshipped", "body": "body\nx",
                          "priority": 4, "tags": ["warning"]}, sort_keys=True, separators=(",", ":"))
    assert c.calls == [(f"factory/nudge/{FP401}", payload, 1, False)]
    assert c.creds == ("u", "s3cret") and c.cid == "factory-nudge"


# ---- 19. config errors exit 2, one stderr line ----
def _cfg_err(tmp_path, toml, *extra, inject=""):
    cfg = tmp_path / "n.toml"
    cfg.write_text(toml, encoding="utf-8")
    dbp = make_db(tmp_path)
    code = (f"import sys\n{inject}\nfrom factory_nudge import cli\n"
            f"sys.exit(cli.main(['--config', r'{cfg}', '--db', r'{dbp}', '--once', '--now', '{NOW}'"
            f"{''.join(', ' + repr(e) for e in extra)}]))")
    r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert len(r.stderr.strip().splitlines()) == 1, r.stderr
    assert r.stdout == ""
    return r.stderr


def test_c19_mqtt_password(tmp_path):
    assert "password" in _cfg_err(tmp_path, '[mqtt]\nhost = "h"\npassword = "x"\n')


def test_c19_mqtt_password_even_in_dry_run(tmp_path):
    _cfg_err(tmp_path, '[mqtt]\npassword = "x"\n', "--dry-run")


def test_c19_ntfy_token(tmp_path):
    assert "token" in _cfg_err(tmp_path, '[ntfy]\ntopic = "t"\ntoken = "x"\n')


def test_c19_ntfy_no_topic(tmp_path):
    _cfg_err(tmp_path, '[nudge]\npublisher = "ntfy"\n')
    r = dry(make_db(tmp_path, name="d2.db"), NOW, cwd=tmp_path)  # same config without topic is fine in dry-run
    assert r.returncode == 0


def test_c19_mqtt_without_paho(tmp_path):
    _cfg_err(tmp_path, '[nudge]\npublisher = "mqtt"\n[mqtt]\nhost = "h"\n',
             inject="sys.modules['paho'] = None")


# ---- 20. precedence ----
def test_c20_precedence(tmp_path):
    good = make_db(tmp_path, name="good.db")
    bogus_env = str(tmp_path / "env-missing.db")
    cfg = tmp_path / "n.toml"
    cfg.write_text(f'[nudge]\ndb = "{(tmp_path / "toml-missing.db").as_posix()}"\n', encoding="utf-8")
    # --db beats env and TOML
    r = run_cli("--config", str(cfg), "--db", str(good), "--once", "--dry-run", "--now", NOW, cwd=tmp_path,
                env_extra={"FACTORY_DB": bogus_env})
    assert r.returncode == 0 and r.stdout == EXPECTED_3
    # env beats TOML
    r = run_cli("--config", str(cfg), "--once", "--dry-run", "--now", NOW, cwd=tmp_path,
                env_extra={"FACTORY_DB": str(good)})
    assert r.returncode == 0 and r.stdout == EXPECTED_3
    r = run_cli("--config", str(cfg), "--once", "--dry-run", "--now", NOW, cwd=tmp_path,
                env_extra={"FACTORY_DB": bogus_env})
    assert r.returncode == 1 and r.stdout == ""
    # TOML used when nothing else
    cfg.write_text(f'[nudge]\ndb = "{good.as_posix()}"\n', encoding="utf-8")
    r = run_cli("--config", str(cfg), "--once", "--dry-run", "--now", NOW, cwd=tmp_path)
    assert r.stdout == EXPECTED_3
    # --threshold 60
    r = dry(good, "2026-12-19T00:53:38+00:00", "--threshold", "60", cwd=tmp_path)
    assert r.returncode == 0 and r.stdout == ""


def test_c20_default_nudge_toml_in_cwd(tmp_path):
    good = make_db(tmp_path, name="good.db")
    (tmp_path / "nudge.toml").write_text(f'[nudge]\ndb = "{good.as_posix()}"\nthreshold_min = 60\n',
                                         encoding="utf-8")
    r = run_cli("--once", "--dry-run", "--now", "2026-12-19T00:53:38+00:00", cwd=tmp_path)
    assert r.returncode == 0 and r.stdout == ""
    r = run_cli("--once", "--dry-run", "--now", NOW, cwd=tmp_path)
    # threshold 60 from ./nudge.toml drops registry-audit (finished 30m before NOW)
    assert r.stdout.startswith("== 17 builds unshipped [0933c83dbdab] ==\n")


# ---- 21. loop ----
def test_c21_run_loop(capsys):
    calls, sleeps = [], []

    def p():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("db locked")

    cli.run_loop(p, sleeps.append, max_polls=3, interval_s=7 * 60)
    assert len(calls) == 3 and sleeps == [420, 420]
    assert len(capsys.readouterr().err.strip().splitlines()) == 1


def test_c21_main_interval_and_ctrl_c(tmp_path):
    dbp = make_db(tmp_path)
    slept = []

    def sleep(s):
        slept.append(s)
        raise KeyboardInterrupt

    rc = cli.main(["--db", str(dbp), "--dry-run", "--interval", "2", "--now", NOW], sleep=sleep)
    assert rc == 0 and slept == [120]


# ---- 22. repo hygiene ----
def test_c22_workflow():
    wf = (REPO / ".github" / "workflows" / "internal-factory-nudge.yml").read_text(encoding="utf-8")
    paths_lines = [line for line in wf.splitlines() if line.strip().startswith("paths:")]
    assert len(paths_lines) == 2 and all("projects/internal/factory-nudge/**" in p for p in paths_lines)
    assert 'working-directory: "projects/internal/factory-nudge"' in wf
    assert 'python-version: "3.12"' in wf
    for cmd in ('python -m pip install -e ".[dev]"', "python -m ruff check .", "python -m pytest -q"):
        assert f"run: {cmd}" in wf


def test_c22_no_factory_changes():
    r = subprocess.run(["git", "status", "--porcelain", "--", "factory"], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""
    r = subprocess.run(["git", "diff", "--name-only", "main", "--", "factory"], cwd=REPO,
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""


def test_c22_readme():
    t = (PROJECT / "README.md").read_text(encoding="utf-8")
    for s in ("NUDGE_NTFY_TOKEN", "NUDGE_MQTT_PASSWORD", "FACTORY_DB", "schtasks"):
        assert s in t
