"""'Clicks today' from a per-day baseline of the cumulative click total, kept in SQLite.

shortlinks-api only exposes cumulative clicks, so today's clicks are the current total minus the
total seen at the first successful fetch of the local day. The result says honestly when that
baseline was taken late (first run mid-day) or had to be reset (a link was deleted).
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from threading import Lock
from zoneinfo import ZoneInfo

LATE_AFTER = timedelta(minutes=15)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS baselines (
    day TEXT PRIMARY KEY,
    total INTEGER NOT NULL,
    taken_at TEXT NOT NULL,
    reset INTEGER NOT NULL DEFAULT 0
)
"""


@dataclass(frozen=True)
class ClicksToday:
    value: int
    detail: str | None


def local_day_start(now_local: datetime) -> datetime:
    """Local midnight of `now_local`'s day, as an aware datetime in the same zone."""
    return datetime.combine(now_local.date(), time(0), tzinfo=now_local.tzinfo)


def describe(taken_at: datetime, reset: bool) -> str | None:
    """'since HH:MM' when the baseline does not cover the whole day, else None."""
    late = taken_at - local_day_start(taken_at) > LATE_AFTER
    return f"since {taken_at:%H:%M}" if reset or late else None


class BaselineStore:
    """Opens a short-lived connection per call, so the file is only created on first use."""

    def __init__(self, path: str, tz: ZoneInfo) -> None:
        self._path = path
        self._tz = tz
        self._lock = Lock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path)
        conn.execute(_SCHEMA)
        return conn

    def clicks_today(self, total: int, now: datetime) -> ClicksToday:
        """Record `total` seen at `now` (aware) and return today's clicks."""
        now_local = now.astimezone(self._tz)
        day = now_local.date().isoformat()
        with self._lock, closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT total, taken_at, reset FROM baselines WHERE day = ?", (day,)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO baselines (day, total, taken_at, reset) VALUES (?, ?, ?, 0)",
                    (day, total, now_local.isoformat()),
                )
                return ClicksToday(0, describe(now_local, reset=False))
            base_total, taken_at_raw, reset = row
            if total < base_total:
                conn.execute(
                    "UPDATE baselines SET total = ?, taken_at = ?, reset = 1 WHERE day = ?",
                    (total, now_local.isoformat(), day),
                )
                return ClicksToday(0, describe(now_local, reset=True))
            taken_at = datetime.fromisoformat(taken_at_raw).astimezone(self._tz)
            return ClicksToday(total - base_total, describe(taken_at, reset=bool(reset)))
