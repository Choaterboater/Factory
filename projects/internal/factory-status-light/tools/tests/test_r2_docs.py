"""Release 2 docs and config checks (SPEC.md criteria 24-27), written by the test step (Sentinel)."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
README = (PROJECT / "README.md").read_text(encoding="utf-8")


def colour_rows() -> list[str]:
    section = README.split("## What the colours mean", 1)[1].split("\n## ", 1)[0]
    return [ln for ln in section.splitlines() if ln.startswith("|") and not ln.startswith("|--")][1:]


def test_r2_c24_magenta_is_row_3_of_colour_table():
    rows = colour_rows()
    assert len(rows) == 7
    assert "(120,0,120)" in rows[2] and "2 s on, 2 s off" in rows[2] and "`blocked=1`" in rows[2]
    assert "daemon=0" in rows[1] and "failed=1" in rows[3]


def test_r2_c24_protocol_section_shows_five_fields_and_default():
    proto = README.split("### The line protocol", 1)[1].split("\n### ", 1)[0]
    assert "S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1>" in proto
    assert re.search(r"default to `running=0 paused=0 failed=0 daemon=1\s+blocked=0`", proto)


def test_r2_c25_clearing_magenta_note():
    note = README.split("### Clearing magenta", 1)[1].split("\n### ", 1)[0]
    assert "gh auth login" in note
    assert "10 minutes" in note
    assert "build's page" in note or "build page" in note
    assert "skipped in config" in note
    assert "running" in note and "hides" in note


def test_r2_c26_known_gap_and_not_seen_on_board():
    assert "`failed=1` still can't fire" in README
    assert "`last_finished`" in README
    status = re.sub(r"\s+", " ", README.split("**Status:**", 1)[1].split("\n\n", 1)[0])
    assert "Nobody has flashed a board" in status
    assert re.search(r"neither .* nor the release 2 magenta .* have been seen on real hardware", status)


def test_r2_c27_commands_test_unchanged_and_endpoint_row():
    now = json.loads((PROJECT / ".factory" / "project.json").read_text(encoding="utf-8"))
    rel = (PROJECT / ".factory" / "project.json").relative_to(PROJECT.parents[2]).as_posix()
    try:
        old = subprocess.run(["git", "show", f"4856383:{rel}"], cwd=PROJECT, capture_output=True, text=True,
                             check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("release 1 commit not available")
    assert now["commands"]["test"] == json.loads(old)["commands"]["test"]
    cmds = README.split("## Commands", 1)[1].split("\n## ", 1)[0]
    assert "python -m unittest discover -s tests -p test_web.py" in cmds
