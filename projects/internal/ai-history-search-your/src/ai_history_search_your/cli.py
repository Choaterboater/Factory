"""`ai-history` command line: index, ask, timeline, files."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import sqlite3
import sys
from collections.abc import Sequence
from typing import Any

from . import __version__, paths, query
from .indexer import Fts5Unavailable, open_for_write, open_read_only, run_index


class CliError(Exception):
    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def _date(value: str) -> str:
    try:
        return dt.date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from exc


def _positive_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}") from exc
    if n < 1:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}")
    return n


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", help=f"index DB path (env {paths.DB_ENV}; default: per-user data dir)")
    common.add_argument("--json", action="store_true", help="print one JSON document on stdout")

    parser = argparse.ArgumentParser(
        prog="ai-history",
        description="Search your own Claude Code transcripts locally. Never writes to the transcript folder.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{index,ask,timeline,files}")

    p = sub.add_parser("index", parents=[common], help="build or update the index (only changed files)")
    p.add_argument("--root", help=f"transcript root (env {paths.ROOT_ENV}; default ~/.claude/projects)")

    p = sub.add_parser("ask", parents=[common], help="full-text search: what did I ask about X")
    p.add_argument("query", help="search words (ANDed); use --raw for FTS5 syntax")
    p.add_argument("--role", choices=["user", "assistant", "all"], default="user")
    p.add_argument("--include-subagents", action="store_true", help="also search sidechain messages")
    p.add_argument("--entrypoint", help="only this entrypoint (e.g. cli, sdk-cli)")
    p.add_argument("--project", help="case-insensitive substring of the session cwd")
    p.add_argument("--since", type=_date, help="only messages on or after YYYY-MM-DD (UTC)")
    p.add_argument(
        "--exclude-session", action="append", metavar="ID",
        help=f"hide this session (repeatable; env {paths.EXCLUDE_ENV}, comma-separated)",
    )
    p.add_argument("--limit", type=_positive_int, default=20)
    p.add_argument("--raw", action="store_true", help="pass the query to FTS5 MATCH unchanged")

    p = sub.add_parser("timeline", parents=[common], help="sessions of one project, oldest first")
    p.add_argument("project", nargs="?", help="case-insensitive substring of the session cwd")

    p = sub.add_parser("files", parents=[common], help="files a session changed (Edit/Write/NotebookEdit)")
    p.add_argument("session", help="full session id or a unique prefix")
    return parser


def _emit_json(data: Any) -> None:
    print(json.dumps(data, indent=2))


def _cmd_index(args: argparse.Namespace) -> int:
    root = paths.resolve_root(args.root, os.environ)
    db = paths.resolve_db(args.db, os.environ)
    if not root.is_dir():
        raise CliError(f"transcript root not found: {root}", 2)
    if paths.is_inside(db, root):
        raise CliError(f"refusing to write the index DB inside the transcript root: {db}", 2)
    conn = open_for_write(db)
    try:
        report = run_index(conn, root).to_dict()
    finally:
        conn.close()
    if args.json:
        _emit_json(report)
    else:
        print(
            f"{report['files_seen']} files: {report['indexed']} indexed, "
            f"{report['unchanged']} unchanged, {report['missing']} missing"
        )
        print(f"{report['messages_indexed']} messages indexed this run, {report['db_messages']} in the DB")
        if report["bad_lines"]:
            print(f"{report['bad_lines']} unreadable lines skipped")
        if report["other_types"]:
            others = ", ".join(f"{k} {v}" for k, v in report["other_types"].items())
            print(f"other record types skipped: {others}")
        print(f"DB: {db}")
    return 0


def _open_existing(args: argparse.Namespace) -> sqlite3.Connection:
    db = paths.resolve_db(args.db, os.environ)
    if not db.is_file():
        raise CliError(f"index DB not found: {db}; run 'ai-history index' first", 1)
    return open_read_only(db)


def _cmd_ask(args: argparse.Namespace) -> int:
    conn = _open_existing(args)
    try:
        hits = query.ask(
            conn,
            args.query,
            role=args.role,
            include_subagents=args.include_subagents,
            entrypoint=args.entrypoint,
            project=args.project,
            since=args.since,
            exclude_sessions=paths.resolve_excludes(args.exclude_session, os.environ),
            limit=args.limit,
            raw=args.raw,
        )
    finally:
        conn.close()
    if args.json:
        _emit_json(hits)
        return 0
    if not hits:
        print("no matches")
    for hit in hits:
        flags = []
        if hit["role"] != "user":
            flags.append(hit["role"])
        if hit["is_sidechain"]:
            flags.append("subagent")
        if hit["source_missing"]:
            flags.append("source deleted")
        extra = f"  ({', '.join(flags)})" if flags else ""
        print(f"{hit['timestamp'] or '?'}  {(hit['session_id'] or '?')[:8]}  {hit['cwd'] or '?'}{extra}")
        print(f"  {hit['snippet']}")
        print(f"  {hit['resume']}")
        print()
    return 0


def _cmd_timeline(args: argparse.Namespace) -> int:
    conn = _open_existing(args)
    try:
        sessions = query.timeline(conn, args.project)
    finally:
        conn.close()
    if args.json:
        _emit_json(sessions)
        return 0
    if not sessions:
        print("no sessions")
    for s in sessions:
        start = (s["start"] or "?")[:16].replace("T", " ")
        print(
            f"{start}  {s['session_id'][:8]}  {s['prompts']:>3} prompts  "
            f"[{s['git_branch'] or '-'}]  {s['cwd'] or '?'}  {s['title'] or ''}"
        )
    return 0


def _cmd_files(args: argparse.Namespace) -> int:
    conn = _open_existing(args)
    try:
        result = query.files(conn, args.session)
    finally:
        conn.close()
    if args.json:
        _emit_json(result)
        return 0
    for f in result["files"]:
        print(f["path"])
    print(f"{result['bash_calls']} Bash calls. {result['note']}")
    return 0


COMMANDS = {"index": _cmd_index, "ask": _cmd_ask, "timeline": _cmd_timeline, "files": _cmd_files}


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="replace")  # transcript text may not fit the console codepage
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        return COMMANDS[args.command](args)
    except (CliError, query.QueryError) as exc:
        print(f"ai-history: {exc}", file=sys.stderr)
        return exc.exit_code
    except Fts5Unavailable as exc:
        print(f"ai-history: {exc}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"ai-history: database error: {exc}", file=sys.stderr)
        return 1
