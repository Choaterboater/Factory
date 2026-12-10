"""SQLite-backed storage for short links. The only module that touches sqlite3."""

import secrets
import sqlite3
import string
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from .models import LinkRecord

CODE_ALPHABET = string.ascii_letters + string.digits
GENERATED_CODE_LENGTH = 7
MAX_GENERATE_ATTEMPTS = 10

_SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    code            TEXT PRIMARY KEY,
    url             TEXT NOT NULL,
    clicks          INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    last_clicked_at TEXT
)
"""
_COLUMNS = "code, url, clicks, created_at, last_clicked_at"


class CodeTakenError(Exception):
    """Raised when a custom code is already in use."""


def generate_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(GENERATED_CODE_LENGTH))


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _record(row: tuple) -> LinkRecord:
    code, url, clicks, created_at, last_clicked_at = row
    return LinkRecord(
        code=code,
        url=url,
        clicks=clicks,
        created_at=created_at,
        last_clicked_at=last_clicked_at,
    )


class LinkRepository:
    """Thread-safe repository over a single SQLite connection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
        self._lock = Lock()
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.execute(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def create(self, url: str, code: str | None = None) -> LinkRecord:
        """Insert a link. Generates a random code when none is given (retrying on collision)."""
        attempts = 1 if code is not None else MAX_GENERATE_ATTEMPTS
        for _ in range(attempts):
            candidate = code if code is not None else generate_code()
            created_at = _now()
            try:
                with self._lock:
                    self._conn.execute(
                        "INSERT INTO links (code, url, clicks, created_at) VALUES (?, ?, 0, ?)",
                        (candidate, url, created_at),
                    )
            except sqlite3.IntegrityError:
                continue
            return LinkRecord(
                code=candidate, url=url, clicks=0, created_at=created_at, last_clicked_at=None
            )
        if code is not None:
            raise CodeTakenError(code)
        raise RuntimeError("could not generate a unique code")

    def get(self, code: str) -> LinkRecord | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {_COLUMNS} FROM links WHERE code = ?", (code,)
            ).fetchone()
        return _record(row) if row else None

    def list(self, limit: int = 50, offset: int = 0) -> list[LinkRecord]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {_COLUMNS} FROM links ORDER BY created_at DESC, rowid DESC "
                "LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [_record(row) for row in rows]

    def delete(self, code: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM links WHERE code = ?", (code,))
        return cursor.rowcount > 0

    def record_click(self, code: str) -> str | None:
        """Atomically count one click and return the target URL, or None if unknown."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = self._conn.execute(
                    "UPDATE links SET clicks = clicks + 1, last_clicked_at = ? WHERE code = ?",
                    (_now(), code),
                )
                row = None
                if cursor.rowcount:
                    row = self._conn.execute(
                        "SELECT url FROM links WHERE code = ?", (code,)
                    ).fetchone()
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
        return row[0] if row else None
