"""Command-line interface for scripts-reship-pending-py (internal)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__, runner
from .core import format_table, summarise

DEFAULT_BASE = "origin/main"
FALLBACK_BASE = "main"


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def _default_repo() -> str:
    return os.environ.get("FACTORY_HOME") or os.getcwd()


def _cmd_reship(args: argparse.Namespace) -> int:
    repo = Path(args.repo or _default_repo()).resolve()
    db_arg = args.db or os.environ.get("FACTORY_DB") or str(repo / "factory.db")
    db = Path(db_arg).resolve()
    if not db.is_file():
        _log(f"error: database not found: {db}")
        return 2

    if not args.dry_run:
        problem = runner.gh_gate()
        if problem:
            _log(problem)
            return 1

    if not args.no_fetch:
        res = runner.git(repo, "fetch", "origin")
        if res.returncode != 0:
            reason = (res.stderr.strip().splitlines() or ["unknown error"])[-1]
            _log(f"warning: git fetch origin failed, continuing: {reason}")

    base = args.base
    if base is None:
        base = DEFAULT_BASE
        if not runner.ref_exists(repo, base):
            _log(f"base {DEFAULT_BASE} not found, using {FALLBACK_BASE}")
            base = FALLBACK_BASE

    rows = runner.reship(repo, db, base, args.dry_run, args.timeout, _log)
    summary = summarise(rows)

    if args.json:
        print(json.dumps({"base": base, "dry_run": args.dry_run, "rows": rows, "summary": summary},
                         indent=2))
    else:
        print(format_table(rows, args.dry_run))

    if args.dry_run:
        return 0
    return 1 if summary["failed"] or summary["not_attempted"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts-reship-pending-py",
        description="Reship every unshipped factory build once gh is logged in again.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser(
        "reship",
        help="ship the newest unshipped build on each branch",
        description=(
            "Check gh auth, pick the newest unshipped build per branch, skip branches 0 ahead "
            "of the base, run 'python -m factory.cli ship <id>' for each and stop at the first "
            "HTTP 401. Run 'gh auth login -h github.com' first, and try --dry-run before a real run."
        ),
    )
    p.add_argument("--repo", help="factory repo (default: $FACTORY_HOME, else current directory)")
    p.add_argument("--db", help="builds database, opened read-only "
                   "(default: $FACTORY_DB, else <repo>/factory.db)")
    p.add_argument("--base", help=f"base ref for the ahead count (default: {DEFAULT_BASE}, "
                   f"falling back to {FALLBACK_BASE})")
    p.add_argument("--no-fetch", action="store_true", help="skip 'git fetch origin'")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan only; calls neither gh nor ship")
    p.add_argument("--json", action="store_true", help="one JSON document on stdout")
    p.add_argument("--timeout", type=float, default=300,
                   help="seconds per ship call (default: 300)")
    p.set_defaults(func=_cmd_reship)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
