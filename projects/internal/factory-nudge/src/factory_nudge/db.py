"""F1: read-only access to factory.db. Every read opens, queries and closes."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DB = "D:/factory/factory.db"
SIGNED_OUT = "GitHub is signed out"
SIGNED_IN = "GitHub is signed in again"


@dataclass
class Snapshot:
    """What one poll needs from the database."""

    builds: list[dict] = field(default_factory=list)  # latest row per key
    kv: dict[str, tuple[str, str]] = field(default_factory=dict)  # key -> (value, updated_at)
    signed_out_since: str | None = None  # ts of a signed-out event not followed by signed-in


def connect_ro(path: str | Path) -> sqlite3.Connection:
    """Open the DB read-only. mode=ro (not immutable=1) so the -wal file is honoured."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def read(path: str | Path) -> Snapshot:
    """Read the latest build per key, the two kv signals and the GitHub sign-out event."""
    with closing(connect_ro(path)) as conn:
        conn.row_factory = sqlite3.Row
        builds = [
            dict(r)
            for r in conn.execute(
                "SELECT b.id, b.key, b.status, b.error, b.finished_at FROM builds b "
                "JOIN (SELECT key, MAX(id) AS mid FROM builds GROUP BY key) l ON b.id = l.mid "
                "ORDER BY b.id"
            )
        ]
        kv = {
            r["key"]: (r["value"], r["updated_at"])
            for r in conn.execute(
                "SELECT key, value, updated_at FROM kv WHERE key IN ('github:auth', 'daemon:heartbeat')"
            )
        }
        row = conn.execute(
            "SELECT ts, message FROM events WHERE substr(message, 1, ?) = ? OR substr(message, 1, ?) = ? "
            "ORDER BY id DESC LIMIT 1",
            (len(SIGNED_OUT), SIGNED_OUT, len(SIGNED_IN), SIGNED_IN),
        ).fetchone()
    since = row["ts"] if row is not None and row["message"].startswith(SIGNED_OUT) else None
    return Snapshot(builds=builds, kv=kv, signed_out_since=since)
