"""One poll: read the DB, evaluate rules, apply the re-alert rule against state, publish."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from factory_nudge import state as state_mod
from factory_nudge.db import Snapshot
from factory_nudge.publish import Publisher
from factory_nudge.rules import Alert, Settings, evaluate, parse_ts

ALERT_PRIORITY, ALERT_TAGS = 4, ["warning"]
RESOLVED_PRIORITY, RESOLVED_TAGS = 2, ["white_check_mark"]
RESOLVED_BODY = "No longer seen."


@dataclass
class PollResult:
    sent: list[str] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (fingerprint, error)

    @property
    def ok(self) -> bool:
        return not self.failed


def _due(alert: Alert, entry: dict, now: datetime, settings: Settings) -> bool:
    last = parse_ts(entry["last_sent"])
    if alert.count == entry.get("count"):
        return settings.remind_after.total_seconds() > 0 and now - last >= settings.remind_after
    return now - last >= settings.min_gap


def apply(
    alerts: list[Alert],
    alerts_state: dict[str, dict],
    publisher: Publisher,
    now: datetime,
    settings: Settings,
) -> tuple[dict[str, dict], PollResult]:
    """Pure re-alert core: returns the new state map. A failed publish leaves its entry untouched."""
    new = {fp: dict(v) for fp, v in alerts_state.items()}
    result = PollResult()
    stamp = now.isoformat()
    active = set()
    for alert in alerts:
        fp = alert.fingerprint
        if fp in active:
            continue
        active.add(fp)
        entry = new.get(fp)
        try:
            if entry is not None and not _due(alert, entry, now, settings):
                continue
        except (KeyError, TypeError, ValueError):
            entry = None  # malformed entry: treat as new
        try:
            publisher.publish(fp, alert.title, alert.body, ALERT_PRIORITY, list(ALERT_TAGS))
        except Exception as ex:  # any publisher failure is reported, not fatal
            result.failed.append((fp, f"{type(ex).__name__}: {ex}"))
            continue
        first = entry.get("first_sent", stamp) if entry else stamp
        new[fp] = {
            "title": alert.title,
            "count": alert.count,
            "keys": list(alert.keys),
            "first_sent": first,
            "last_sent": stamp,
        }
        result.sent.append(fp)

    for fp in sorted(set(new) - active):
        title = f"Resolved: {new[fp].get('title', fp)}"
        try:
            publisher.publish(fp, title, RESOLVED_BODY, RESOLVED_PRIORITY, list(RESOLVED_TAGS))
        except Exception as ex:
            result.failed.append((fp, f"{type(ex).__name__}: {ex}"))
            continue
        del new[fp]
        result.resolved.append(fp)
    return new, result


def poll(
    read: Callable[[], Snapshot],
    publisher: Publisher,
    now: datetime,
    settings: Settings,
    state_path: str | Path | None,
) -> PollResult:
    """Run one poll. state_path=None is dry-run: every active alert goes out, no state I/O."""
    alerts = evaluate(read(), now, settings)
    if state_path is None:
        result = PollResult()
        for a in alerts:
            publisher.publish(a.fingerprint, a.title, a.body, ALERT_PRIORITY, list(ALERT_TAGS))
            result.sent.append(a.fingerprint)
        return result
    old = state_mod.load(state_path)
    new, result = apply(alerts, old, publisher, now, settings)
    state_mod.save(state_path, new)  # always: also repairs a corrupt file
    return result
