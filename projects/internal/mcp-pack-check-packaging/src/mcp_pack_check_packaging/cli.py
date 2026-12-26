"""`mcp-pack-check PROJECT_DIR`: install a Python MCP server fresh and smoke-test its console script."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
import tomllib
from collections.abc import Sequence
from pathlib import Path

from mcp_pack_check_packaging import install
from mcp_pack_check_packaging.checks import (
    FAIL,
    PASS,
    SKIP,
    WARN,
    Row,
    minimal_env,
    pick_script,
    read_scripts,
)
from mcp_pack_check_packaging.probe import probe

PIP_TAIL_LINES = 20
LATER_ROWS = ("install", "script-found", "initialize", "tools/list", "clean-exit", "stdout-clean")


class UsageError(Exception):
    pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mcp-pack-check",
        description=(
            "Install a Python MCP server project into a fresh temporary venv (non-editable pip install), "
            "start its [project.scripts] command over stdio, and check initialize, tools/list, tool "
            "schemas and descriptions, stdout hygiene and clean exit. Exit 0 = pass, 1 = a check "
            "failed, 2 = usage error. WARNING: this runs the target project's code."
        ),
    )
    p.add_argument("project_dir", metavar="PROJECT_DIR", help="folder containing pyproject.toml")
    p.add_argument("--script", metavar="NAME", help="console script to test when several are declared")
    p.add_argument(
        "--env",
        metavar="KEY=VALUE",
        action="append",
        default=[],
        help="extra environment variable for the server (repeatable); the server otherwise gets a minimal env",
    )
    p.add_argument("--json", action="store_true", help="print one JSON object instead of the table")
    p.add_argument("--timeout", type=float, default=20.0, metavar="SECONDS", help="per-request timeout (default 20)")
    p.add_argument(
        "--exit-timeout", type=float, default=10.0, metavar="SECONDS",
        help="time allowed to exit after stdin closes (default 10)",
    )
    p.add_argument(
        "--install-timeout", type=float, default=600.0, metavar="SECONDS",
        help="time allowed for pip install (default 600)",
    )
    p.add_argument(
        "--protocol-version", default="2025-06-18", metavar="STR",
        help="protocolVersion sent in initialize (default 2025-06-18); any version the server returns is accepted",
    )
    p.add_argument("--keep-venv", action="store_true", help="keep the temporary venv and print its path on stderr")
    return p


def parse_env(pairs: Sequence[str]) -> dict[str, str]:
    env: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise UsageError(f"--env needs KEY=VALUE, got {pair!r}")
        env[key] = value
    return env


def _skip_rest(rows: list[Row], failed: str, names: Sequence[str]) -> None:
    rows.extend(Row(n, SKIP, f"skipped: {failed} failed") for n in names)


def _rmtree(path: Path) -> None:
    for attempt in range(5):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            if attempt == 4:
                print(f"mcp-pack-check: could not delete {path}", file=sys.stderr)
                return
            time.sleep(0.5)


def run_checks(project: Path, args: argparse.Namespace, extra_env: dict[str, str]) -> tuple[list[Row], str | None]:
    """Run all rows for `project`. Returns (rows, chosen script name)."""
    rows: list[Row] = []
    scripts = read_scripts(project / "pyproject.toml")
    status, detail, chosen = pick_script(scripts, args.script)
    rows.append(Row("entry-point", status, detail))
    if chosen is None:
        _skip_rest(rows, "entry-point", LATER_ROWS)
        return rows, None

    tmp = Path(tempfile.mkdtemp(prefix="mcp-pack-check-"))
    try:
        venv_dir = tmp / "venv"
        start = time.monotonic()
        try:
            python = install.make_venv(venv_dir)
        except Exception as exc:  # venv creation can fail in many OS-specific ways
            rows.append(Row("install", FAIL, f"could not create venv: {exc}"))
            _skip_rest(rows, "install", LATER_ROWS[1:])
            return rows, chosen
        result = install.pip_install(python, project, args.install_timeout)
        if result.returncode != 0:
            tail = [ln for ln in result.stderr.splitlines() if ln.strip()][-PIP_TAIL_LINES:]
            rows.append(Row("install", FAIL, "\n".join([f"pip install exited {result.returncode}", *tail])))
            _skip_rest(rows, "install", LATER_ROWS[1:])
            return rows, chosen
        rows.append(Row("install", PASS, f"pip install {project.name} in {time.monotonic() - start:.1f}s"))

        exe = install.script_path(venv_dir, chosen)
        if not exe.is_file():
            rows.append(Row("script-found", FAIL, f"expected {exe} (not looked up on PATH)"))
            _skip_rest(rows, "script-found", LATER_ROWS[2:])
            return rows, chosen
        rows.append(Row("script-found", PASS, str(exe)))

        rows.extend(
            probe(
                [str(exe)],
                env=minimal_env(extra_env),
                timeout=args.timeout,
                exit_timeout=args.exit_timeout,
                protocol_version=args.protocol_version,
            )
        )
        return rows, chosen
    finally:
        if args.keep_venv:
            print(f"mcp-pack-check: kept venv at {tmp}", file=sys.stderr)
        else:
            _rmtree(tmp)


def render_table(rows: Sequence[Row]) -> str:
    width = max(len(r.name) for r in rows)
    lines = []
    for r in rows:
        first, *rest = r.detail.splitlines() or [""]
        lines.append(f"{r.status}  {r.name.ljust(width)}  {first}".rstrip())
        lines.extend(f"      {ln}" for ln in rest)
    counts = {s: sum(1 for r in rows if r.status == s) for s in (PASS, FAIL, WARN, SKIP)}
    verdict = "FAIL" if counts[FAIL] else "PASS"
    lines.append(
        f"RESULT: {verdict} ({counts[PASS]} passed, {counts[FAIL]} failed, "
        f"{counts[WARN]} warned, {counts[SKIP]} skipped)"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project = Path(args.project_dir).resolve()
    try:
        extra_env = parse_env(args.env)
        if not project.is_dir():
            raise UsageError(f"not a directory: {args.project_dir}")
        pyproject = project / "pyproject.toml"
        if not pyproject.is_file():
            raise UsageError(f"no pyproject.toml in {project}")
        try:
            read_scripts(pyproject)
        except (tomllib.TOMLDecodeError, OSError) as exc:
            raise UsageError(f"cannot parse {pyproject}: {exc}") from exc
    except UsageError as exc:
        print(f"mcp-pack-check: {exc}", file=sys.stderr)
        return 2

    rows, chosen = run_checks(project, args, extra_env)
    ok = not any(r.status == FAIL for r in rows)
    if args.json:
        print(json.dumps({"project": str(project), "script": chosen, "ok": ok, "checks": [r.as_dict() for r in rows]}))
    else:
        out = render_table(rows)
        try:
            print(out)
        except UnicodeEncodeError:
            sys.stdout.buffer.write((out + "\n").encode("utf-8", errors="replace"))
    sys.stdout.flush()
    return 0 if ok else 1
