"""Pure audit logic: no I/O, no module state, never mutates its input.

``audit(reg)`` groups registry rows whose ``created_at`` values chain together within
``gap_s`` seconds (single linkage) and classifies each group as a farm, transfer,
rename or burst. ``format_text(report)`` renders the short human summary.
"""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import combinations
from typing import Any

KINDS = ("farm", "transfer", "rename", "burst")
_EARLIEST = datetime.min.replace(tzinfo=UTC)


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _split(key: str) -> tuple[str, str]:
    owner, _, name = key.partition("/")
    return owner, name


def _seen_rank(key: str, row: dict) -> tuple[datetime, datetime, str]:
    first = _parse(row.get("first_seen")) or _EARLIEST
    last = _parse(row.get("last_seen")) or _EARLIEST
    return first, last, key


def _pair(a: dict, b: dict, kind: str, rows: dict[str, dict]) -> dict:
    keep, drop = sorted((a["key"], b["key"]), key=lambda k: _seen_rank(k, rows[k]))[::-1]
    detail = "same-name-different-owner" if kind == "transfer" else "same-owner-different-name"
    return {
        "kind": kind,
        "keep": keep,
        "drop": drop,
        "created_at": a["created_at"],
        "reasons": ["same-created-second", detail],
    }


def _duplicates(members: list[dict], rows: dict[str, dict]) -> list[dict]:
    by_second: dict[datetime, list[dict]] = {}
    for m in members:
        by_second.setdefault(m["dt"].replace(microsecond=0), []).append(m)
    found = []
    for same in by_second.values():
        for a, b in combinations(same, 2):
            same_owner = a["owner"] == b["owner"]
            same_name = a["name"] == b["name"]
            if same_name and not same_owner:
                found.append(_pair(a, b, "transfer", rows))
            elif same_owner and not same_name:
                found.append(_pair(a, b, "rename", rows))
    return found


def _classify(members: list[dict], gap_s: int, rows: dict[str, dict]) -> tuple[dict, list[dict]]:
    dups = _duplicates(members, rows)
    in_pair = {k for d in dups for k in (d["keep"], d["drop"])}
    rest = [m for m in members if m["key"] not in in_pair]
    owners = {m["owner"] for m in members}
    names = {m["name"] for m in members}
    reasons = [f"created-within-{gap_s}s", f"distinct-owners:{len(owners)}", f"distinct-names:{len(names)}"]

    if len({m["owner"] for m in rest}) >= 2 and len({m["name"] for m in rest}) >= 2:
        kind = "farm"
    elif dups:
        kind = "transfer" if any(d["kind"] == "transfer" for d in dups) else "rename"
    else:
        kind = "burst"
        if len(owners) == 1:
            reasons.append("same-owner-burst")

    confidence = None
    if kind == "farm":
        confidence = "weak" if len(members) == 2 else "strong"

    first, last = members[0], members[-1]
    group = {
        "kind": kind,
        "size": len(members),
        "repos": [m["key"] for m in members],
        "owners": len(owners),
        "names": len(names),
        "start": first["created_at"],
        "end": last["created_at"],
        "span_s": int((last["dt"] - first["dt"]).total_seconds()),
        "confidence": confidence,
        "reasons": reasons,
    }
    return group, dups


def audit(reg: dict, gap_s: int = 5) -> dict:
    """Group and classify registry rows created within ``gap_s`` seconds of each other.

    ``reg`` maps ``"owner/name"`` to a row dict with at least ``created_at``. Rows that are
    not dicts, whose key has no ``/``, or whose ``created_at`` is missing/unparseable are
    skipped and counted. Returns the report dict described in README.md (without ``source``).
    """
    if gap_s < 0:
        raise ValueError("gap_s must be >= 0")

    rows: dict[str, dict] = {}
    entries: list[dict] = []
    skipped = 0
    for key, row in reg.items():
        if not isinstance(row, dict) or not isinstance(key, str) or "/" not in key:
            skipped += 1
            continue
        dt = _parse(row.get("created_at"))
        if dt is None:
            skipped += 1
            continue
        owner, name = _split(key)
        rows[key] = row
        entries.append(
            {
                "key": key,
                "owner": owner.lower(),
                "name": name.lower(),
                "dt": dt,
                "created_at": row["created_at"],
            }
        )
    entries.sort(key=lambda e: (e["dt"], e["key"]))

    chains: list[list[dict]] = []
    for e in entries:
        if chains and (e["dt"] - chains[-1][-1]["dt"]).total_seconds() <= gap_s:
            chains[-1].append(e)
        else:
            chains.append([e])

    groups: list[dict] = []
    duplicates: list[dict] = []
    for chain in chains:
        if len(chain) < 2:
            continue
        group, dups = _classify(chain, gap_s, rows)
        groups.append(group)
        duplicates.extend(dups)

    summary = {"groups": len(groups), "repos": sum(g["size"] for g in groups)}
    summary.update({k: sum(1 for g in groups if g["kind"] == k) for k in KINDS})
    summary["duplicates"] = len(duplicates)
    return {
        "gap_s": gap_s,
        "rows": len(reg),
        "skipped": skipped,
        "summary": summary,
        "groups": groups,
        "duplicates": duplicates,
    }


def format_text(report: dict) -> str:
    """Render a report as a header line, one line per group, then one per duplicate."""
    s = report["summary"]
    lines = [
        f"{s['groups']} groups / {s['repos']} repos: {s['farm']} farm, {s['transfer']} transfer, "
        f"{s['rename']} rename, {s['burst']} burst"
    ]
    for g in report["groups"]:
        conf = f" ({g['confidence']})" if g["confidence"] else ""
        lines.append(
            f"{g['kind']}{conf} x{g['size']} {g['start']} +{g['span_s']}s: {', '.join(g['repos'])}"
        )
    for d in report["duplicates"]:
        lines.append(f"{d['kind']}: keep {d['keep']}, drop {d['drop']} ({d['created_at']})")
    return "\n".join(lines)


def _is_small(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value <= 1


def star_packs(reg: dict, min_group: int = 5) -> dict:
    """Find star-packs: ``min_group`` or more rows first seen on the same day with the same stars.

    Rows are grouped by ``(first_seen[:10], stars)``. A row is skipped (and counted) when it is
    not a dict, its key is not a ``str`` containing ``/``, ``first_seen`` is not a string of at
    least 10 characters, or ``stars`` is not an ``int`` (``bool`` excluded). ``created_at`` is not
    required. A group is ``strong`` when at least 80 % of its members have ``size_mb <= 1``.
    Pure: no I/O, never mutates ``reg``. Raises ``ValueError`` if ``min_group < 2``.
    """
    if min_group < 2:
        raise ValueError("min_group must be >= 2")

    buckets: dict[tuple[str, int], list[tuple[str, dict]]] = {}
    skipped = 0
    for key, row in reg.items():
        if not isinstance(row, dict) or not isinstance(key, str) or "/" not in key:
            skipped += 1
            continue
        first_seen = row.get("first_seen")
        stars = row.get("stars")
        if not isinstance(first_seen, str) or len(first_seen) < 10:
            skipped += 1
            continue
        if not isinstance(stars, int) or isinstance(stars, bool):
            skipped += 1
            continue
        buckets.setdefault((first_seen[:10], stars), []).append((key, row))

    groups: list[dict] = []
    for (day, stars), members in buckets.items():
        size = len(members)
        if size < min_group:
            continue
        small = sum(1 for _, row in members if _is_small(row.get("size_mb")))
        owners = {_split(key)[0].lower() for key, _ in members}
        groups.append(
            {
                "kind": "star-pack",
                "first_seen": day,
                "stars": stars,
                "size": size,
                "small": small,
                "owners": len(owners),
                "confidence": "strong" if small * 5 >= size * 4 else "weak",
                "repos": sorted(key for key, _ in members),
                "reasons": ["same-first-seen-day", f"stars:{stars}", f"size<=1mb:{small}/{size}"],
            }
        )
    groups.sort(key=lambda g: (-g["size"], g["first_seen"], g["stars"]))

    strong = sum(1 for g in groups if g["confidence"] == "strong")
    return {
        "min_group": min_group,
        "rows": len(reg),
        "skipped": skipped,
        "summary": {
            "groups": len(groups),
            "repos": sum(g["size"] for g in groups),
            "strong": strong,
            "weak": len(groups) - strong,
        },
        "groups": groups,
    }


def format_star_packs(result: dict) -> str:
    """Render a ``star_packs()`` result as a header line plus one ASCII line per group."""
    s = result["summary"]
    lines = [f"{s['groups']} star-packs / {s['repos']} repos: {s['strong']} strong, {s['weak']} weak"]
    for g in result["groups"]:
        lines.append(
            f"star-pack ({g['confidence']}) x{g['size']} {g['first_seen']} stars={g['stars']} "
            f"small={g['small']}/{g['size']}: {', '.join(g['repos'])}"
        )
    return "\n".join(lines)
