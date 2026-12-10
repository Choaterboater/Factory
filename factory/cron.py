"""Tiny 5-field cron matcher (minute hour day-of-month month day-of-week, local time), DOT-Deck style.

Supports *, lists (1,5), ranges (1-5), steps (*/15, 0-30/10), month/day names, 7 == Sunday and the
aliases @hourly @daily @weekly @monthly @yearly. When both day-of-month and day-of-week are restricted
either may match (classic cron)."""
import datetime as dt

ALIASES = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0",
           "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *"}
NAMES = {**{m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)},
         **{d: i for i, d in enumerate("sun mon tue wed thu fri sat".split())}}
RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


class CronError(ValueError):
    pass


def _num(tok):
    tok = tok.lower()
    if tok in NAMES:
        return NAMES[tok]
    if not tok.isdigit():
        raise CronError(f"bad cron value {tok!r}")
    return int(tok)


def _field(text, lo, hi) -> set[int]:
    out = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
            if step < 1:
                raise CronError("cron step must be >= 1")
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (_num(x) for x in part.split("-", 1))
        else:
            a = _num(part)
            b = hi if step > 1 else a
        if not (lo <= a <= hi and lo <= b <= hi) or a > b:
            raise CronError(f"cron value out of range: {text!r}")
        out.update(range(a, b + 1, step))
    return out


def parse(expr: str):
    expr = (expr or "").strip()
    expr = ALIASES.get(expr.lower(), expr)
    parts = expr.split()
    if len(parts) != 5:
        raise CronError(f"cron needs 5 fields: {expr!r}")
    fields = [_field(p, lo, hi) for p, (lo, hi) in zip(parts, RANGES)]
    if 7 in fields[4]:
        fields[4] = (fields[4] - {7}) | {0}
    return fields, parts[2] != "*", parts[4] != "*"


def valid(expr: str) -> bool:
    try:
        parse(expr)
        return True
    except (CronError, ValueError):
        return False


def matches(expr: str, when: dt.datetime) -> bool:
    (mins, hours, doms, months, dows), dom_set, dow_set = parse(expr)
    if when.minute not in mins or when.hour not in hours or when.month not in months:
        return False
    dom_ok = when.day in doms
    dow_ok = (when.isoweekday() % 7) in dows
    if dom_set and dow_set:
        return dom_ok or dow_ok
    return dom_ok and dow_ok


def due(expr: str, last: dt.datetime | None, now: dt.datetime) -> bool:
    """True once per matching minute: now matches and we have not fired in this same minute."""
    if not expr or not matches(expr, now):
        return False
    stamp = now.replace(second=0, microsecond=0)
    return last is None or last.replace(second=0, microsecond=0) < stamp


def next_fire(expr: str, after: dt.datetime, horizon_days=366) -> dt.datetime | None:
    t = after.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    end = t + dt.timedelta(days=horizon_days)
    (mins, hours, _, months, _), _, _ = parse(expr)
    while t < end:
        if t.month not in months:
            t = (t.replace(day=1, hour=0, minute=0) + dt.timedelta(days=32)).replace(day=1)
            continue
        if t.hour not in hours:
            t = t.replace(minute=0) + dt.timedelta(hours=1)
            continue
        if matches(expr, t):
            return t
        t += dt.timedelta(minutes=1)
    return None
