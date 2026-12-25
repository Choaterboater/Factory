"""Shared checks for the bridge tests (SPEC release 2 criterion 19, release 3 criterion 28).

Every line `build_line` returns during any in-process test is checked here: at most 64 characters before
the "\\n", the six known keys in protocol order, the first five 0 or 1 and count 0 to 99 with no leading
zero. The CLI tests run the bridge in a subprocess and check their stdout with `assert_protocol_line`
directly.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_bridge as sb  # noqa: E402

LINE_RE = re.compile(r"S running=[01] paused=[01] failed=[01] daemon=[01] blocked=[01] count=(0|[1-9][0-9]?)\n")
LINE_MAX = 64

checked_lines: list[str] = []  # every line seen, so a test can prove the wrapper ran


def assert_protocol_line(line: str) -> None:
    assert LINE_RE.fullmatch(line), f"not a 6-field protocol line: {line!r}"
    assert len(line) - 1 <= LINE_MAX, f"{len(line) - 1} characters: {line!r}"


@pytest.fixture(autouse=True)
def _check_every_built_line(monkeypatch):
    real = sb.build_line

    def checked(status, now):
        line = real(status, now)
        if line is not None:
            assert_protocol_line(line)
            checked_lines.append(line)
        return line

    monkeypatch.setattr(sb, "build_line", checked)
    yield
