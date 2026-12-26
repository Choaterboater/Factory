"""Real installs into fresh venvs (network to PyPI). Criteria 5, 6, 7 and 9."""

import os
import re
import time

import pytest

from conftest import FIXTURES, NOTES_MCP, parse_table, run_cli

pytestmark = pytest.mark.slow


def _env_with_tmp(tmp_path):
    env = dict(os.environ)
    for key in ("TEMP", "TMP", "TMPDIR"):
        env[key] = str(tmp_path)
    return env


def test_notes_mcp_passes():
    assert NOTES_MCP.is_dir(), f"must-pass target missing: {NOTES_MCP}"
    proc = run_cli(str(NOTES_MCP))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = parse_table(proc.stdout)
    assert list(rows) == [
        "entry-point",
        "install",
        "script-found",
        "initialize",
        "tools/list",
        "schema:list_notes",
        "schema:read_note",
        "schema:search_notes",
        "description:list_notes",
        "description:read_note",
        "description:search_notes",
        "clean-exit",
        "stdout-clean",
    ]
    assert all(status == "PASS" for status, _ in rows.values()), proc.stdout
    assert "notes-mcp = notes_mcp.server:main" in rows["entry-point"][1]
    assert "3 tools" in rows["tools/list"][1]
    assert proc.stdout.splitlines()[-1].startswith("RESULT: PASS (13 passed, 0 failed, 0 warned, 0 skipped)")


def test_broken_entry_fails():
    start = time.monotonic()
    proc = run_cli(str(FIXTURES / "broken_entry"))
    assert time.monotonic() - start < 120 + 60  # install time plus probe; must not hang
    assert proc.returncode == 1, proc.stdout + proc.stderr
    rows = parse_table(proc.stdout)
    for name in ("entry-point", "install", "script-found"):
        assert rows[name][0] == "PASS", proc.stdout
    assert rows["initialize"][0] == "FAIL"
    assert "mian" in proc.stdout
    assert rows["tools/list"][0] == "SKIP"
    assert rows["clean-exit"][0] == "FAIL"
    assert re.search(r"exit code [1-9]\d*", rows["clean-exit"][1]), rows["clean-exit"]


def test_bad_schema_fails_and_cleans_temp(tmp_path):
    proc = run_cli(str(FIXTURES / "bad_schema"), env=_env_with_tmp(tmp_path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    rows = parse_table(proc.stdout)
    fails = [name for name, (status, _) in rows.items() if status == "FAIL"]
    assert fails == ["schema:bad_tool"], proc.stdout
    for name in (
        "entry-point",
        "install",
        "script-found",
        "initialize",
        "tools/list",
        "description:bad_tool",
        "clean-exit",
        "stdout-clean",
    ):
        assert rows[name][0] == "PASS", proc.stdout
    assert proc.stdout.splitlines()[-1].startswith("RESULT: FAIL (8 passed, 1 failed, 0 warned, 0 skipped)")
    assert not list(tmp_path.glob("mcp-pack-check-*"))


def test_keep_venv_keeps_and_reports(tmp_path):
    import shutil

    proc = run_cli(str(FIXTURES / "bad_schema"), "--keep-venv", env=_env_with_tmp(tmp_path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    kept = list(tmp_path.glob("mcp-pack-check-*"))
    try:
        assert len(kept) == 1
        assert str(kept[0]) in proc.stderr
    finally:
        for path in kept:
            shutil.rmtree(path, ignore_errors=True)
