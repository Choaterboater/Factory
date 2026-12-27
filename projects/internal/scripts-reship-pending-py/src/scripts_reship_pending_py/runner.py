"""Side effects for reship: read-only DB, gh gate, git queries and the ship subprocess."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import make_row, parse_ship_result, plan_builds

GH_MISSING = "gh not found on PATH: install GitHub CLI and run gh auth login -h github.com"
GH_LOGGED_OUT = "gh is not logged in: run gh auth login -h github.com"
NOT_ATTEMPTED = "not attempted (stopped at 401)"


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


def run(
    cmd: Sequence[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> Result:
    """Run one external command, capturing text output. Never raises on non-zero exit."""
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout
        err = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
        return Result(-1, out or "", err or "", timed_out=True)
    except OSError as exc:
        return Result(127, "", str(exc))
    return Result(proc.returncode, proc.stdout or "", proc.stderr or "")


def load_unshipped(db: Path) -> list[tuple[int, str]]:
    """Read (id, branch) of every unshipped build, opening the DB strictly read-only."""
    uri = db.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.execute("SELECT id, branch FROM builds WHERE status = 'unshipped'")
        return [(int(i), b or "") for i, b in cur.fetchall()]
    finally:
        conn.close()


def gh_gate() -> str | None:
    """Return an error line if gh is missing or logged out, else None."""
    gh = shutil.which("gh")
    if not gh:
        return GH_MISSING
    if run([gh, "auth", "status"]).returncode != 0:
        return GH_LOGGED_OUT
    return None


def git(repo: Path, *args: str) -> Result:
    return run(["git", *args], cwd=repo)


def ref_exists(repo: Path, ref: str) -> bool:
    return git(repo, "rev-parse", "--verify", "--quiet", ref).returncode == 0


def resolve_branch(repo: Path, branch: str) -> str | None:
    if not branch:
        return None
    for ref in (branch, f"origin/{branch}"):
        if ref_exists(repo, ref):
            return ref
    return None


def ahead_count(repo: Path, base: str, ref: str) -> int | None:
    res = git(repo, "rev-list", "--count", f"{base}..{ref}")
    if res.returncode != 0:
        return None
    try:
        return int(res.stdout.strip())
    except ValueError:
        return None


def ship(repo: Path, db: Path, build_id: int, timeout: float) -> Result:
    env = dict(os.environ)
    env["FACTORY_DB"] = str(db)
    return run(
        [sys.executable, "-m", "factory.cli", "ship", str(build_id)],
        cwd=repo,
        env=env,
        timeout=timeout,
    )


def reship(
    repo: Path,
    db: Path,
    base: str,
    dry_run: bool,
    timeout: float,
    log: Callable[[str], None],
) -> list[dict[str, Any]]:
    """Plan and (unless dry_run) ship every newest-per-branch unshipped build.

    Returns all rows: planned outcomes plus superseded rows.
    """
    planned, rows = plan_builds(load_unshipped(db))
    stopped = False
    for build_id, branch in planned:
        if stopped:
            rows.append(make_row(build_id, branch, "not_attempted", NOT_ATTEMPTED))
            continue
        ref = resolve_branch(repo, branch)
        if ref is None:
            rows.append(make_row(build_id, branch, "failed", "branch not found"))
            continue
        ahead = ahead_count(repo, base, ref)
        if ahead is None:
            rows.append(make_row(build_id, branch, "failed", f"cannot count {base}..{ref}"))
            continue
        if ahead == 0:
            rows.append(make_row(build_id, branch, "skipped", f"0 ahead of {base}", ahead))
            continue
        if dry_run:
            rows.append(make_row(build_id, branch, "would_ship", "would ship", ahead))
            continue
        log(f"shipping #{build_id} ({branch}, {ahead} ahead)")
        res = ship(repo, db, build_id, timeout)
        if res.timed_out:
            rows.append(make_row(build_id, branch, "failed", f"timeout after {timeout:g}s", ahead))
            continue
        status, pr_url, detail, is_auth = parse_ship_result(res.returncode, res.stdout, res.stderr)
        rows.append(make_row(build_id, branch, status, detail, ahead, pr_url))
        if is_auth:
            log(f"stopping: #{build_id} hit a 401")
            stopped = True
    rows.sort(key=lambda r: r["build"])
    return rows
