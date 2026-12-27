"""SQLite schema, FTS5 check and the incremental, read-only-towards-the-root indexer."""

from __future__ import annotations

import os
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .parse import FileResult, parse_lines

FTS5_MISSING = "SQLite FTS5 is not available"

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok'
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL,
    session_id TEXT,
    role TEXT NOT NULL,
    timestamp TEXT,
    cwd TEXT,
    git_branch TEXT,
    entrypoint TEXT,
    is_sidechain INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_file ON messages(file);
CREATE INDEX IF NOT EXISTS messages_session ON messages(session_id);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    text, content='messages', content_rowid='id', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TABLE IF NOT EXISTS edits (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL,
    session_id TEXT,
    path TEXT NOT NULL,
    tool TEXT NOT NULL,
    timestamp TEXT,
    is_sidechain INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS edits_file ON edits(file);
CREATE INDEX IF NOT EXISTS edits_session ON edits(session_id);
CREATE TABLE IF NOT EXISTS titles (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL,
    session_id TEXT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS titles_file ON titles(file);
CREATE TABLE IF NOT EXISTS bash_calls (
    file TEXT NOT NULL,
    session_id TEXT,
    count INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS bash_calls_file ON bash_calls(file);
"""

PER_FILE_TABLES = ("messages", "edits", "titles", "bash_calls")


class Fts5Unavailable(RuntimeError):
    """Raised when the linked SQLite library was built without FTS5."""


def check_fts5(conn: Any) -> None:
    """Create and drop a throwaway FTS5 table in the temp schema; works on read-only connections."""
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.ai_history_fts5_probe USING fts5(x)")
        conn.execute("DROP TABLE temp.ai_history_fts5_probe")
    except sqlite3.OperationalError as exc:
        raise Fts5Unavailable(f"{FTS5_MISSING} ({exc})") from exc


def open_for_write(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    try:
        check_fts5(conn)
        conn.executescript(SCHEMA)
    except Exception:
        conn.close()
        raise
    return conn


def open_read_only(db: Path) -> sqlite3.Connection:
    """Open an existing DB read-only. The caller must have checked that it exists."""
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        check_fts5(conn)
    except Exception:
        conn.close()
        raise
    return conn


@dataclass
class IndexReport:
    files_seen: int = 0
    indexed: int = 0
    unchanged: int = 0
    missing: int = 0
    records: Counter[str] = field(default_factory=Counter)
    messages_indexed: int = 0
    other_types: Counter[str] = field(default_factory=Counter)
    bad_lines: int = 0
    db_messages: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "files_seen": self.files_seen,
            "indexed": self.indexed,
            "unchanged": self.unchanged,
            "missing": self.missing,
            "records": dict(sorted(self.records.items())),
            "messages_indexed": self.messages_indexed,
            "other_types": dict(sorted(self.other_types.items())),
            "bad_lines": self.bad_lines,
            "db_messages": self.db_messages,
        }


def parse_file(path: Path) -> FileResult:
    """Read a transcript strictly in binary read mode and parse it."""
    with open(path, "rb") as fh:
        return parse_lines(fh)


def _store_file(conn: sqlite3.Connection, rel: str, size: int, mtime_ns: int, res: FileResult) -> None:
    """Replace one file's rows in a single transaction."""
    with conn:
        for table in PER_FILE_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE file = ?", (rel,))
        conn.executemany(
            "INSERT INTO messages (file, session_id, role, timestamp, cwd, git_branch, entrypoint,"
            " is_sidechain, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (rel, m.session_id, m.role, m.timestamp, m.cwd, m.git_branch, m.entrypoint,
                 int(m.is_sidechain), m.text)
                for m in res.messages
            ],
        )
        conn.executemany(
            "INSERT INTO edits (file, session_id, path, tool, timestamp, is_sidechain)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(rel, e.session_id, e.path, e.tool, e.timestamp, int(e.is_sidechain)) for e in res.edits],
        )
        conn.executemany(
            "INSERT INTO titles (file, session_id, kind, title) VALUES (?, ?, ?, ?)",
            [(rel, sid, kind, title) for (sid, kind), title in res.titles.items()],
        )
        conn.executemany(
            "INSERT INTO bash_calls (file, session_id, count) VALUES (?, ?, ?)",
            [(rel, sid, n) for sid, n in res.bash_calls.items()],
        )
        conn.execute(
            "INSERT INTO files (path, size, mtime_ns, status) VALUES (?, ?, ?, 'ok')"
            " ON CONFLICT(path) DO UPDATE SET size = excluded.size,"
            " mtime_ns = excluded.mtime_ns, status = 'ok'",
            (rel, size, mtime_ns),
        )


def run_index(conn: sqlite3.Connection, root: Path) -> IndexReport:
    """Index every `**/*.jsonl` under `root` whose (size, mtime_ns) changed since the last run."""
    report = IndexReport()
    known = {
        path: (size, mtime_ns, status)
        for path, size, mtime_ns, status in conn.execute(
            "SELECT path, size, mtime_ns, status FROM files"
        )
    }
    seen: set[str] = set()
    for path in sorted(root.rglob("*.jsonl")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        st = os.stat(path)
        seen.add(rel)
        report.files_seen += 1
        prev = known.get(rel)
        if prev is not None and prev[2] == "ok" and (prev[0], prev[1]) == (st.st_size, st.st_mtime_ns):
            report.unchanged += 1
            continue
        res = parse_file(path)
        _store_file(conn, rel, st.st_size, st.st_mtime_ns, res)
        report.indexed += 1
        report.records.update(res.records)
        report.other_types.update(res.other_types)
        report.messages_indexed += len(res.messages)
        report.bad_lines += res.bad_lines

    gone = [rel for rel, (_, _, status) in known.items() if rel not in seen and status != "missing"]
    with conn:
        conn.executemany("UPDATE files SET status = 'missing' WHERE path = ?", [(r,) for r in gone])
    report.missing = conn.execute("SELECT COUNT(*) FROM files WHERE status = 'missing'").fetchone()[0]
    report.db_messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    return report
