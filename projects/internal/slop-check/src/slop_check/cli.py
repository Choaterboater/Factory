"""Command-line interface: `slop-check PATH... [--json] [--max N] [--ignore WORD]... [--strict]`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from . import __version__
from .core import check_paths
from .rules import RULES, active_rules


def _non_negative_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from None
    if n < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {n}")
    return n


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slop-check",
        description="Flag AI-writing cliches in markdown files, skipping code, front matter and URLs.",
        epilog="Exit codes: 0 = findings within --max, 1 = over --max, 2 = usage error or bad path.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="PATH",
        help="markdown file, directory (searched for *.md / *.markdown) or - for stdin",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON on stdout")
    parser.add_argument(
        "--max",
        type=_non_negative_int,
        default=0,
        metavar="N",
        help="allowed number of findings before exiting 1 (default: 0)",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="WORD",
        help="drop findings by rule id or matched phrase (repeatable)",
    )
    parser.add_argument(
        "--strict", action="store_true", help="also run opt-in rules (em-dash, rule-of-three)"
    )
    parser.add_argument(
        "--list-rules", action="store_true", help="print every rule and exit (honours --json)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _list_rules(as_json: bool) -> int:
    if as_json:
        rows = [
            {
                "id": r.id,
                "category": r.category,
                "default_on": r.default_on,
                "suggestion": r.suggestion,
            }
            for r in RULES
        ]
        print(json.dumps(rows, indent=2))
        return 0
    id_w = max(len(r.id) for r in RULES)
    cat_w = max(len(r.category) for r in RULES)
    for r in RULES:
        on = "on" if r.default_on else "off"
        print(f"{r.id:<{id_w}}  {r.category:<{cat_w}}  {on:<3}  {r.suggestion}")
    return 0


def _check(args: argparse.Namespace) -> int:
    results, errors = check_paths(args.paths, active_rules(args.strict), args.ignore)
    for path, reason in errors:
        print(f"error: {path}: {reason}", file=sys.stderr)
    total = sum(len(f) for _, f in results)
    ok = total <= args.max
    if args.json:
        doc = {
            "files": [
                {"path": path, "findings": [f.to_dict() for f in findings]}
                for path, findings in results
            ],
            "total": total,
            "max": args.max,
            "ok": ok,
        }
        print(json.dumps(doc, indent=2))
    else:
        for path, findings in results:
            for f in findings:
                print(f"{path}:{f.line}:{f.col}: {f.rule}: {f.match} ({f.suggestion})")
        print(
            f"{total} finding(s) in {len(results)} file(s); "
            f"max {args.max}: {'OK' if ok else 'FAIL'}"
        )
    if errors:
        return 2
    return 0 if ok else 1


def _safe_streams() -> None:
    # A cp1252 console or pipe can't encode every character a markdown file holds.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: Sequence[str] | None = None) -> int:
    _safe_streams()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if not args.list_rules and not args.paths:
            parser.error("at least one PATH is required (or use --list-rules)")
    except SystemExit as exc:  # argparse: --help/--version (0) or usage error (2)
        return exc.code if isinstance(exc.code, int) else 2
    if args.list_rules:
        return _list_rules(args.json)
    return _check(args)


if __name__ == "__main__":
    raise SystemExit(main())
