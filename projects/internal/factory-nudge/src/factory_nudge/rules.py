"""F2 + F3: turn a Snapshot into the list of active alerts. Pure functions, no I/O."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from factory_nudge.db import Snapshot

ALERT_STATUSES = ("fail", "error", "unshipped")
NO_ERROR = "(no error text)"
HINTS = (
    (("HTTP 401", "gh auth login"), "run gh auth login"),
    (("interrupted: the factory service stopped",), "restart the factory daemon"),
    (("checks still failing",), "open the build's REVIEW.md / FIXES.md"),
)
MAX_KEYS = 5


@dataclass(frozen=True)
class Settings:
    threshold: timedelta = timedelta(minutes=30)
    stale_after: timedelta = timedelta(minutes=15)
    min_gap: timedelta = timedelta(minutes=60)
    remind_after: timedelta = timedelta(hours=24)  # zero turns reminders off


@dataclass(frozen=True)
class Alert:
    fingerprint: str
    title: str
    body: str
    count: int
    keys: tuple[str, ...] = ()


def parse_ts(value: str) -> datetime:
    """ISO-8601 to an aware datetime; naive values are taken as UTC."""
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def first_line(error: str | None) -> str:
    lines = (error or "").splitlines()
    text = " ".join(lines[0].split()) if lines else ""
    return text or NO_ERROR


def fingerprint(status: str, line: str) -> str:
    return hashlib.sha1(f"{status}\n{line}".encode()).hexdigest()[:12]


def hint(error: str | None) -> str | None:
    text = error or ""
    for needles, fix in HINTS:
        if any(n in text for n in needles):
            return fix
    return None


def fmt_age(seconds: float) -> str:
    s = max(0, int(seconds))
    if s >= 86400:
        return f"{s // 86400}d"
    if s >= 3600:
        return f"{s // 3600}h"
    return f"{s // 60}m"


def build_alerts(builds: list[dict], now: datetime, threshold: timedelta) -> list[Alert]:
    """One alert per (status, first_line) over eligible latest builds."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for b in builds:
        if b.get("status") not in ALERT_STATUSES or not b.get("finished_at"):
            continue
        finished = parse_ts(b["finished_at"])
        if now - finished <= threshold:
            continue
        key = (b["status"], first_line(b.get("error")))
        groups.setdefault(key, []).append({**b, "_finished": finished})

    alerts = []
    for (status, line) in sorted(groups):
        rows = groups[(status, line)]
        n = len(rows)
        keys = tuple(sorted(r["key"] for r in rows))
        oldest = min(r["_finished"] for r in rows)
        body = [line]
        fix = next((h for h in (hint(r.get("error")) for r in rows) if h), None)
        if fix:
            body.append(f"Fix: {fix}")
        body.append(f"Oldest: {fmt_age((now - oldest).total_seconds())} ago")
        shown = ", ".join(keys[:MAX_KEYS])
        if n > MAX_KEYS:
            shown += f" (+{n - MAX_KEYS} more)"
        body.append(f"Keys: {shown}")
        alerts.append(
            Alert(
                fingerprint=fingerprint(status, line),
                title=f"{n} build{'s' if n != 1 else ''} {status}",
                body="\n".join(body),
                count=n,
                keys=keys,
            )
        )
    return alerts


def _json(value: str):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def github_alert(snap: Snapshot, now: datetime, threshold: timedelta) -> Alert | None:
    if "github:auth" not in snap.kv:
        return None
    value, updated_at = snap.kv["github:auth"]
    auth = _json(value)
    if not isinstance(auth, dict) or auth.get("ok") is not False:
        return None
    since_raw = snap.signed_out_since or auth.get("checked") or updated_at
    try:
        since = parse_ts(since_raw)
    except (TypeError, ValueError):
        return None
    if now - since <= threshold:
        return None
    detail = str(auth.get("detail") or "gh is not authenticated")
    age = fmt_age((now - since).total_seconds())
    return Alert(
        fingerprint="github-auth",
        title="GitHub signed out",
        body=f"{detail}\nFix: run gh auth login\nSince: {age} ago",
        count=1,
    )


def stale_alert(snap: Snapshot, now: datetime, stale_after: timedelta) -> Alert | None:
    if "daemon:heartbeat" not in snap.kv:
        return None
    beat = _json(snap.kv["daemon:heartbeat"][0])
    try:
        last = parse_ts(beat)
    except (TypeError, ValueError):
        return None
    if now - last <= stale_after:  # also covers a heartbeat in the future
        return None
    return Alert(
        fingerprint="daemon-stale",
        title="Factory daemon silent",
        body=f"Last heartbeat: {fmt_age((now - last).total_seconds())} ago\nFix: restart the factory daemon",
        count=1,
    )


def evaluate(snap: Snapshot, now: datetime, settings: Settings) -> list[Alert]:
    """All active alerts, in the spec's order: build groups, github-auth, daemon-stale."""
    alerts = build_alerts(snap.builds, now, settings.threshold)
    for extra in (
        github_alert(snap, now, settings.threshold),
        stale_alert(snap, now, settings.stale_after),
    ):
        if extra is not None:
            alerts.append(extra)
    return alerts
