"""Usage and subscription rate limits.

Every run's cost/tokens are already in the runs table; this module summarises them and spots rate-limit
answers ("usage limit reached", "429", "resets at 3pm"...). A limited engine is backed off in kv
(key "backoff:<engine>") so the daemon skips it, falls through to the next harness in the agent's chain
or requeues the task until the limit resets."""
import datetime as dt
import re

from . import state

PATTERNS = [r"rate[ _-]?limit", r"usage limit", r"limit reached", r"\b429\b", r"too many requests", r"quota",
            r"overloaded", r"resource[_ ]exhausted", r"credit balance is too low", r"out of (?:credits|tokens)",
            r"try again (?:later|in)", r"limit (?:will )?reset"]
LIMIT_RE = re.compile("|".join(PATTERNS), re.I)
RESET_RE = re.compile(r"(?:resets?|reset at|try again in)\s*(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)
IN_RE = re.compile(r"(?:in|after)\s+(\d+)\s*(second|sec|s|minute|min|m|hour|hr|h)s?\b", re.I)
DEFAULT_BACKOFF_MIN = 30


def rate_limited(text: str) -> bool:
    return bool(text and LIMIT_RE.search(text))


def reset_time(text: str, now: dt.datetime) -> dt.datetime:
    """Best guess at when the limit lifts (UTC)."""
    m = IN_RE.search(text or "")
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()[0]
        return now + dt.timedelta(seconds=n * {"s": 1, "m": 60, "h": 3600}[unit])
    m = RESET_RE.search(text or "")
    if m and m.group(3):
        hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        local = dt.datetime.now().astimezone()
        cand = local.replace(hour=hour, minute=int(m.group(2) or 0), second=0, microsecond=0)
        if cand <= local:
            cand += dt.timedelta(days=1)
        return cand.astimezone(dt.timezone.utc)
    return now + dt.timedelta(minutes=DEFAULT_BACKOFF_MIN)


def back_off(conn, engine, text="", now=None) -> dt.datetime:
    now = now or dt.datetime.now(dt.timezone.utc)
    until = reset_time(text, now)
    state.put(conn, f"backoff:{engine}", {"until": until.isoformat(timespec="seconds"), "reason": (text or "")[:300]})
    state.event(conn, f"Engine {engine} rate-limited until {until:%Y-%m-%d %H:%M} UTC", kind="usage", level="warning")
    return until


def limited_engines(conn, now=None) -> dict:
    """{engine: until} for engines still backing off; expired entries are cleared."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = {}
    for key, val in state.items(conn, "backoff:").items():
        until = state.parse_ts(val.get("until"))
        if until and until > now:
            out[key.split(":", 1)[1]] = until
        else:
            state.delete(conn, key)
    return out


def clear(conn, engine=None):
    for key in state.items(conn, "backoff:"):
        if engine is None or key == f"backoff:{engine}":
            state.delete(conn, key)


def summary(conn, days=30) -> dict:
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat(timespec="seconds")
    rows = conn.execute(
        "SELECT engine, agent, COUNT(*) n, SUM(status = 'ok') ok, COALESCE(SUM(cost_usd), 0) cost, "
        "COALESCE(SUM(duration_secs), 0) secs FROM runs WHERE started_at >= ? GROUP BY engine, agent "
        "ORDER BY cost DESC, n DESC", (since,)).fetchall()
    by_engine: dict = {}
    for r in rows:
        e = by_engine.setdefault(r["engine"], {"engine": r["engine"], "runs": 0, "ok": 0, "cost": 0.0, "secs": 0.0})
        e["runs"] += r["n"]; e["ok"] += r["ok"] or 0; e["cost"] += r["cost"]; e["secs"] += r["secs"]
    return {"days": days, "rows": [dict(r) for r in rows], "engines": list(by_engine.values()),
            "total_cost": sum(e["cost"] for e in by_engine.values()),
            "total_runs": sum(e["runs"] for e in by_engine.values()),
            "limited": {k: v.isoformat(timespec="minutes") for k, v in limited_engines(conn).items()}}
