"""Pure logic for reship: planning, result parsing, summary and table output."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

AUTH_FAILURE_MARKERS = ("HTTP 401", "Requires authentication")

STATUSES = ("shipped", "skipped", "failed", "not_attempted", "superseded", "would_ship")

_URL_RE = re.compile(r"https://\S+")


def make_row(
    build: int,
    branch: str,
    status: str,
    detail: str = "",
    ahead: int | None = None,
    pr_url: str | None = None,
) -> dict[str, Any]:
    return {
        "build": build,
        "branch": branch,
        "ahead": ahead,
        "status": status,
        "pr_url": pr_url,
        "detail": detail,
    }


def plan_builds(
    rows: Iterable[tuple[int, str]],
) -> tuple[list[tuple[int, str]], list[dict[str, Any]]]:
    """Split unshipped (id, branch) rows into the newest build per branch and the rest.

    Returns (planned, superseded): planned is a list of (id, branch) sorted by id ascending;
    superseded is a list of row dicts with status ``superseded``, also sorted by id.
    """
    newest: dict[str, int] = {}
    all_rows = [(int(i), b or "") for i, b in rows]
    for build_id, branch in all_rows:
        if branch not in newest or build_id > newest[branch]:
            newest[branch] = build_id
    planned = sorted((i, b) for b, i in newest.items())
    superseded = [
        make_row(i, b, "superseded", f"superseded by #{newest[b]}")
        for i, b in sorted(all_rows)
        if newest[b] != i
    ]
    return planned, superseded


def last_line(*texts: str) -> str:
    lines = [ln.strip() for t in texts for ln in (t or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def parse_ship_result(
    exit_code: int, stdout: str, stderr: str
) -> tuple[str, str | None, str, bool]:
    """Interpret one ``factory.cli ship`` call.

    Returns (status, pr_url, detail, is_auth_failure).
    """
    stdout = stdout or ""
    stderr = stderr or ""
    if exit_code == 0:
        match = _URL_RE.search(stdout)
        pr_url = match.group(0) if match else None
        detail = pr_url or last_line(stdout, stderr) or "shipped"
        return "shipped", pr_url, detail, False
    combined = stdout + "\n" + stderr
    is_auth = any(marker in combined for marker in AUTH_FAILURE_MARKERS)
    detail = last_line(stdout, stderr) or f"exit {exit_code}"
    return "failed", None, detail, is_auth


def summarise(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    summary = {s: 0 for s in STATUSES}
    for row in rows:
        summary[row["status"]] += 1
    return summary


def summary_line(summary: dict[str, int], dry_run: bool) -> str:
    if dry_run:
        return (
            f"would ship {summary['would_ship']}, skipped {summary['skipped']}, "
            f"failed {summary['failed']}, superseded {summary['superseded']}"
        )
    return (
        f"shipped {summary['shipped']}, skipped {summary['skipped']}, "
        f"failed {summary['failed']}, not attempted {summary['not_attempted']}, "
        f"superseded {summary['superseded']}"
    )


def format_table(rows: Sequence[dict[str, Any]], dry_run: bool) -> str:
    """Render rows (any order) as a plain-text table sorted by build id, plus a summary line."""
    ordered = sorted(rows, key=lambda r: r["build"])
    cells = [("build", "branch", "ahead", "result")]
    for r in ordered:
        result = r["pr_url"] if r["status"] == "shipped" and r["pr_url"] else r["detail"]
        if r["status"] == "would_ship":
            result = "would ship"
        ahead = "" if r["ahead"] is None else str(r["ahead"])
        cells.append((f"#{r['build']}", r["branch"], ahead, result))
    widths = [max(len(c[i]) for c in cells) for i in range(3)]
    lines = [
        "  ".join(c[i].ljust(widths[i]) for i in range(3)) + "  " + c[3] for c in cells
    ]
    lines = [ln.rstrip() for ln in lines]
    lines.append(summary_line(summarise(rows), dry_run))
    return "\n".join(lines)
