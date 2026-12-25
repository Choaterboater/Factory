"""Shared helpers: a temp WAL copy of the factory.db snapshot and a fake publisher."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT = json.loads((FIXTURES / "snapshot.json").read_text(encoding="utf-8"))
SCHEMA = (FIXTURES / "schema.sql").read_text(encoding="utf-8")
EVENT_COLS = ("id", "ts", "level", "kind", "agent", "task_id", "message")


def make_db(tmp_path: Path, builds=None, kv=None, events=None, name: str = "f.db") -> Path:
    """Build a WAL SQLite file with the real schema. Each argument defaults to the snapshot rows."""
    path = Path(tmp_path) / name
    builds = SNAPSHOT["builds"] if builds is None else builds
    kv = SNAPSHOT["kv"] if kv is None else kv
    events = SNAPSHOT["events"] if events is None else events
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        for b in builds:
            conn.execute(
                "INSERT INTO builds (id, key, status, error, started_at, finished_at) VALUES (?,?,?,?,?,?)",
                (b.get("id"), b["key"], b["status"], b.get("error", ""),
                 b.get("started_at", b.get("finished_at") or "2026-12-25T00:00:00+00:00"),
                 b.get("finished_at")),
            )
        for row in kv:
            conn.execute("INSERT INTO kv VALUES (?,?,?)", (row["key"], row["value"], row["updated_at"]))
        for e in events:
            conn.execute(
                "INSERT INTO events (id, ts, level, kind, agent, task_id, message) VALUES (?,?,?,?,?,?,?)",
                tuple(e.get(c) for c in EVENT_COLS),
            )
        conn.commit()
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()
    return path


def kv_without(key: str) -> list[dict]:
    return [r for r in SNAPSHOT["kv"] if r["key"] != key]


class FakePublisher:
    """Records publish calls; raises for fingerprints in .fail."""

    def __init__(self, fail=()):
        self.calls: list[dict] = []
        self.fail = set(fail)

    def publish(self, fingerprint, title, body, priority, tags):
        if fingerprint in self.fail:
            raise ConnectionError(f"fake failure for {fingerprint}")
        self.calls.append(
            {"fingerprint": fingerprint, "title": title, "body": body, "priority": priority, "tags": tags}
        )

    @property
    def titles(self) -> list[str]:
        return [c["title"] for c in self.calls]


@pytest.fixture
def snapshot_db(tmp_path):
    return make_db(tmp_path)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """No test reads the developer's nudge.toml, FACTORY_DB or secrets."""
    for var in ("FACTORY_DB", "NUDGE_NTFY_TOKEN", "NUDGE_MQTT_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
