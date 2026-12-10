"""Command-line interface for {{project_title}} ({{customer}})."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .core import file_report, greet


def _cmd_greet(args: argparse.Namespace) -> int:
    print(greet(args.name, shout=args.shout))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if not path.exists():
        print(f"error: {path} does not exist", file=sys.stderr)
        return 2
    report = file_report(path, pattern=args.pattern)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for key, value in report.items():
            print(f"{key:>12}: {value}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="{{project_name}}",
        description="{{description}}",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_greet = sub.add_parser("greet", help="print a greeting")
    p_greet.add_argument("name")
    p_greet.add_argument("--shout", action="store_true")
    p_greet.set_defaults(func=_cmd_greet)

    p_report = sub.add_parser("report", help="summarise files under a path")
    p_report.add_argument("path")
    p_report.add_argument("--pattern", default="*", help="glob filter, e.g. '*.py'")
    p_report.add_argument("--json", action="store_true", help="machine-readable output")
    p_report.set_defaults(func=_cmd_report)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
