"""Command-line interface for registry-audit (internal)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .core import audit, format_star_packs, format_text, star_packs

DEFAULT_PATH = "registry.json"

DESCRIPTION = (
    "Offline, read-only CLI that audits a factory registry.json for farm clusters, same-second "
    "transfers and same-second renames, and lists each finding with its reasons as JSON or a "
    "short text summary."
)


def _cmd_check(args: argparse.Namespace) -> int:
    if args.gap < 0:
        print("error: --gap must be >= 0", file=sys.stderr)
        return 2
    if args.min_group < 2:
        print("error: --min-group must be >= 2", file=sys.stderr)
        return 2
    path = Path(args.path)
    if not path.is_file():
        print(f"error: {path} does not exist or is not a file", file=sys.stderr)
        return 2
    try:
        reg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {path} is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(reg, dict):
        print(f"error: {path} must contain a JSON object keyed 'owner/name'", file=sys.stderr)
        return 2

    report = audit(reg, gap_s=args.gap)
    packs = star_packs(reg, min_group=args.min_group)
    if args.json:
        print(json.dumps({"source": str(args.path), **report, "star_packs": packs}, indent=2))
    else:
        print(format_text(report))
        print(format_star_packs(packs))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="registry-audit", description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="audit a registry.json for farms, transfers and renames")
    p_check.add_argument(
        "path", nargs="?", default=DEFAULT_PATH, help="registry file (default: ./registry.json)"
    )
    p_check.add_argument(
        "--gap", type=int, default=5, help="max seconds between consecutive repos in a group (default 5)"
    )
    p_check.add_argument(
        "--min-group",
        type=int,
        default=5,
        help="min repos sharing first-seen day and stars to flag a star-pack (default 5)",
    )
    p_check.add_argument("--json", action="store_true", help="machine-readable output")
    p_check.set_defaults(func=_cmd_check)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 - last-resort guard; exit 1 per the CLI contract
        print(f"error: unexpected failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
