"""Regression tests for the REVIEW.md round-3 finding (see FIXES.md round 3).

One note with a pre-1970 or far-future modification time must not break ``list_notes`` or ``read_note``.
"""

import math
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import Client

from notes_mcp import notes
from notes_mcp.server import list_notes, mcp, read_note

_real_note_stat = notes.note_stat

# Values that broke datetime.fromtimestamp: negative (Windows OSError), past year 9999 (every OS), NaN / inf.
BAD_MTIMES = [-86400.0, 1e12, -1e12, math.nan, math.inf, -math.inf]


def _fake_mtime(monkeypatch: pytest.MonkeyPatch, name: str, mtime: float) -> None:
    """Make ``note_stat`` report ``mtime`` for the note called ``name``; works the same on every OS."""

    def fake(note: notes.NoteFile):
        st = _real_note_stat(note)
        if note.path == name:
            return SimpleNamespace(st_size=st.st_size, st_mtime=mtime)
        return st

    monkeypatch.setattr(notes, "note_stat", fake)


@pytest.mark.parametrize("value", BAD_MTIMES)
def test_mtime_iso_is_total(value: float):
    datetime.fromisoformat(notes.mtime_iso(value))
    datetime.fromisoformat(notes.modified_iso(value))


def test_mtime_iso_values():
    assert notes.mtime_iso(-86400) == "1969-12-31T00:00:00+00:00"
    assert notes.mtime_iso(0) == "1970-01-01T00:00:00+00:00"
    assert notes.mtime_iso(1e12).startswith("9999-12-31T23:59:59")
    assert notes.mtime_iso(-1e12).startswith("0001-01-01T00:00:00")
    assert notes.mtime_iso(1_700_000_000) == "2023-11-14T22:13:20+00:00"


@pytest.mark.parametrize("value", BAD_MTIMES)
def test_bad_mtime_does_not_break_tools(notes_dir: Path, monkeypatch: pytest.MonkeyPatch, value: float):
    _fake_mtime(monkeypatch, "a.md", value)
    listing = list_notes()
    assert [n.path for n in listing.notes] == ["a.md", "sub/b.markdown"]
    for n in listing.notes:
        datetime.fromisoformat(n.modified)
    note = read_note("a.md")
    assert note.title == "Alpha"
    datetime.fromisoformat(note.modified)


@pytest.mark.anyio
@pytest.mark.parametrize("value", [-86400.0, 1e12])
async def test_bad_mtime_through_client(notes_dir: Path, monkeypatch: pytest.MonkeyPatch, value: float):
    _fake_mtime(monkeypatch, "a.md", value)
    async with Client(mcp) as c:
        r = await c.call_tool("list_notes", {})
        assert not r.is_error, r
        assert r.structured_content["count"] == 2
        for n in r.structured_content["notes"]:
            datetime.fromisoformat(n["modified"])
        r = await c.call_tool("read_note", {"path": "a.md"})
        assert not r.is_error, r
        datetime.fromisoformat(r.structured_content["modified"])


@pytest.mark.anyio
async def test_real_pre_1970_file(notes_dir: Path):
    """The reviewer's probe on a real file (this raised OSError on Windows before the fix)."""
    old = notes_dir / "old.md"
    old.write_text("# Old\n")
    try:
        os.utime(old, (-86400, -86400))
    except (OSError, OverflowError, ValueError):
        pytest.skip("filesystem refuses pre-1970 timestamps")
    async with Client(mcp) as c:
        r = await c.call_tool("list_notes", {})
        assert not r.is_error, r
        assert [n["path"] for n in r.structured_content["notes"]] == ["a.md", "old.md", "sub/b.markdown"]
        r = await c.call_tool("read_note", {"path": "old.md"})
        assert not r.is_error, r
        assert r.structured_content["title"] == "Old"
        assert r.structured_content["modified"].startswith("1969-12-31")
