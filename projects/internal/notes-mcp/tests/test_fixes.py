"""Regression tests for the REVIEW.md round-1 findings (see FIXES.md)."""

from pathlib import Path

import pytest
from mcp import Client

from notes_mcp import notes
from notes_mcp.server import list_notes, mcp, read_note, search_notes

_real_read_bytes = Path.read_bytes
_real_open = Path.open


def _deny(name: str):
    def check(self: Path):
        if self.name == name:
            raise PermissionError(13, "Permission denied", str(self))

    return check


@pytest.fixture
def locked(notes_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A third note whose content cannot be read (stat still works), like `icacls /deny (R)`."""
    (notes_dir / "locked.md").write_text("# Locked\napple\n")
    deny = _deny("locked.md")

    def read_bytes(self: Path):
        deny(self)
        return _real_read_bytes(self)

    def open_(self: Path, *args, **kwargs):
        deny(self)
        return _real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(Path, "open", open_)
    return notes_dir


@pytest.fixture
def vanishing(notes_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder walk reports `gone.md`, which is deleted before it is stat()-ed (sync client, atomic save)."""
    real_iter = notes.iter_notes

    def iter_notes(root: Path, subfolder: str = ""):
        found = list(real_iter(root, subfolder))
        found.insert(1, notes.NoteFile(path="gone.md", file=root / "gone.md"))  # never exists on disk
        yield from found

    monkeypatch.setattr(notes, "iter_notes", iter_notes)
    return notes_dir


# ---------- finding 1: unreadable notes ----------


def test_list_notes_survives_unreadable_note(locked: Path):
    result = list_notes()
    assert [n.path for n in result.notes] == ["a.md", "locked.md", "sub/b.markdown"]
    titles = {n.path: n.title for n in result.notes}
    assert titles["a.md"] == "Alpha"
    assert titles["locked.md"] == "locked"  # file-name fallback, entry kept


def test_list_notes_skips_vanished_note(vanishing: Path):
    assert [n.path for n in list_notes().notes] == ["a.md", "sub/b.markdown"]


def test_read_note_unreadable_is_clear_error(locked: Path):
    with pytest.raises(Exception, match=r"Cannot read note 'locked.md': Permission denied"):
        read_note("locked.md")


def test_read_text_and_stat_raise_notes_error(locked: Path, vanishing: Path):
    root = notes.notes_root()
    with pytest.raises(notes.NotesError, match="Permission denied"):
        notes.read_text(notes.resolve_note(root, "locked.md"))
    with pytest.raises(notes.NotesError, match="Cannot read note .gone.md."):
        notes.note_stat(notes.NoteFile(path="gone.md", file=root / "gone.md"))


@pytest.mark.anyio
async def test_unreadable_note_over_mcp(locked: Path):
    async with Client(mcp) as client:
        listing = await client.call_tool("list_notes", {})
        assert not listing.is_error
        assert listing.structured_content["count"] == 3

        bad = await client.call_tool("read_note", {"path": "locked.md"})
        assert bad.is_error
        assert "Cannot read note 'locked.md'" in bad.content[0].text

        search = await client.call_tool("search_notes", {"query": "apple"})
        assert [r["path"] for r in search.structured_content["results"]] == ["a.md", "sub/b.markdown"]

        with pytest.raises(Exception, match="Cannot read note"):
            await client.read_resource("note://locked.md")

        assert not (await client.call_tool("read_note", {"path": "a.md"})).is_error


@pytest.mark.anyio
async def test_vanished_note_over_mcp(vanishing: Path):
    async with Client(mcp) as client:
        listing = await client.call_tool("list_notes", {})
        assert not listing.is_error
        assert listing.structured_content["count"] == 2


# ---------- finding 2: UTF-8 BOM ----------


def test_bom_title_and_content(notes_dir: Path):
    (notes_dir / "bom.md").write_bytes(b"\xef\xbb\xbf# BOM Title\nbody\n")
    note = read_note("bom.md")
    assert note.title == "BOM Title"
    assert note.content == "# BOM Title\nbody\n"
    assert {n.path: n.title for n in list_notes().notes}["bom.md"] == "BOM Title"
    assert search_notes("body").results[0].title == "BOM Title"
    assert notes.note_title("﻿# X\n", "y.md") == "X"


# ---------- finding 3: canonical path ----------


def test_read_note_returns_canonical_path(notes_dir: Path):
    (notes_dir / "sub" / "deep.md").write_text("# Deep\n")
    probe = notes_dir / "SUB" / "DEEP.MD"
    if not probe.is_file():
        pytest.skip("case-sensitive filesystem")
    assert read_note("SUB/DEEP.MD").path == "sub/deep.md"
    assert "sub/deep.md" in [n.path for n in list_notes().notes]


def test_read_note_path_unchanged_when_exact(notes_dir: Path):
    assert read_note("./sub//b.markdown").path == "sub/b.markdown"


# ---------- finding 4: bool max_results ----------


@pytest.mark.anyio
async def test_max_results_rejects_bool_and_advertises_range(notes_dir: Path):
    with pytest.raises(notes.NotesError):
        notes.search(notes.notes_root(), "apple", max_results=True)
    async with Client(mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        schema = tools["search_notes"].input_schema["properties"]["max_results"]
        assert schema["minimum"] == 1 and schema["maximum"] == 100
        assert (await client.call_tool("search_notes", {"query": "apple", "max_results": True})).is_error
        ok = await client.call_tool("search_notes", {"query": "apple", "max_results": 1})
        assert not ok.is_error and len(ok.structured_content["results"]) == 1


# ---------- finding 5: list_notes reads only up to the title ----------


def test_list_notes_title_reads_only_head(notes_dir: Path, monkeypatch: pytest.MonkeyPatch):
    (notes_dir / "big.md").write_text("# Big\n" + "x" * 900_000 + "\n")

    def no_full_read(self: Path):
        raise AssertionError(f"list_notes read the whole file {self}")

    monkeypatch.setattr(Path, "read_bytes", no_full_read)
    titles = {n.path: n.title for n in list_notes().notes}
    assert titles == {"a.md": "Alpha", "big.md": "Big", "sub/b.markdown": "b"}


def test_read_title_matches_note_title(notes_dir: Path):
    cases = {
        "late.md": "intro\n\n#nospace\n# \n#  Late  \n# Second\n",
        "none.md": "no heading\n",
        "crlf.md": "line\r\n# CRLF\r\n",
        "sep.md": "a # Sep\n",
    }
    root = notes.notes_root()
    for name, text in cases.items():
        (notes_dir / name).write_bytes(text.encode())
        nf = notes.resolve_note(root, name)
        assert notes.read_title(nf) == notes.note_title(notes.read_text(nf), name), name
