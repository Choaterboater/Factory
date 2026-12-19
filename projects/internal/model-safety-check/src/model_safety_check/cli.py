"""Command-line interface for model-safety-check."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .core import LOCK_NAME, UsageError, build_lock, scan, templates_in, verify
from .report import dumps, to_json, to_sarif, to_text


def _cmd_scan(args: argparse.Namespace) -> int:
    path = Path(args.path)
    result = scan(path, Path(args.lock) if args.lock else None)
    if args.sarif:
        sarif = to_sarif(result, args.path, is_file=not path.is_dir())
        Path(args.sarif).write_text(dumps(sarif) + "\n", encoding="utf-8")
    print(dumps(to_json(result)) if args.json else to_text(result))
    verdict = result.verdict
    if verdict == "clean" or (verdict == "incomplete" and args.accept_incomplete):
        return 0
    return 1


def _cmd_lock(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    output = Path(args.output) if args.output else directory / LOCK_NAME
    lock, verdict = build_lock(directory, output, args.source, args.force)
    if args.json:
        print(dumps({"lock": output.as_posix(), "files": len(lock["files"]),
                     "ignore": len(lock["ignore"]), "scan_verdict": verdict}))
    else:
        print(f"wrote {output.as_posix()} ({len(lock['files'])} files, "
              f"{len(lock['ignore'])} ignore entries)")
        print(f"scan verdict (information only): {verdict}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    lock_path = Path(args.lock) if args.lock else directory / LOCK_NAME
    summary = verify(directory, lock_path)
    if args.json:
        print(dumps(summary))
    else:
        for key in ("missing", "extra", "changed"):
            for rel in summary[key]:
                print(f"{key.upper():<8} {rel}")
        print("verify: ok" if summary["ok"] else "verify: FAILED")
    return 0 if summary["ok"] else 1


def _write_stdout(text: str) -> None:
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    buffer.write(text.encode("utf-8"))
    buffer.flush()


def _cmd_extract(args: argparse.Namespace) -> int:
    templates = templates_in(Path(args.file))
    if args.json:
        if args.name is not None:
            if args.name not in templates:
                raise UsageError(f"no template named {args.name!r}")
            templates = {args.name: templates[args.name]}
        print(json.dumps({"templates": templates}, indent=2))
        return 0 if templates else 1
    if not templates:
        print(f"no chat template found in {args.file}", file=sys.stderr)
        return 1
    if args.name is not None:
        if args.name not in templates:
            names = ", ".join(templates)
            raise UsageError(f"no template named {args.name!r}; available: {names}")
        _write_stdout(templates[args.name])
        return 0
    if len(templates) > 1:
        print("several templates; choose one with --name:", file=sys.stderr)
        for name in templates:
            print(f"  {name}", file=sys.stderr)
        return 2
    _write_stdout(next(iter(templates.values())))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="model-safety-check",
        description=("Offline safety check for local model files (GGUF, safetensors, pickle) "
                     "and their chat templates. Never renders templates or unpickles anything."),
        epilog="Exit codes: 0 clean, 1 findings, 2 usage error.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="scan a model file or directory")
    p.add_argument("path", help="file or directory to scan")
    p.add_argument("--lock", metavar="FILE", help="verify against this lock and apply its ignores")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--sarif", metavar="FILE", help="also write a SARIF 2.1.0 report")
    p.add_argument("--accept-incomplete", action="store_true",
                   help="exit 0 when the worst verdict is 'incomplete'")
    p.set_defaults(func=_cmd_scan)

    p = sub.add_parser("lock", help="pin sha256 of every file and template in a directory")
    p.add_argument("dir")
    p.add_argument("--output", metavar="FILE", help=f"lock file (default <dir>/{LOCK_NAME})")
    p.add_argument("--source", metavar="TEXT", help="where the files came from (free text)")
    p.add_argument("--force", action="store_true",
                   help="overwrite an existing lock (its ignore list is kept)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=_cmd_lock)

    p = sub.add_parser("verify", help="check a directory against its lock file")
    p.add_argument("dir")
    p.add_argument("--lock", metavar="FILE", help=f"lock file (default <dir>/{LOCK_NAME})")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("extract-template", help="print a chat template for human review")
    p.add_argument("file")
    p.add_argument("--name", help="template name when the file has several")
    p.add_argument("--json", action="store_true", help='print {"templates": {name: text}}')
    p.set_defaults(func=_cmd_extract)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
