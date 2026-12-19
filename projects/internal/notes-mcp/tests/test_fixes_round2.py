"""Regression tests for the REVIEW.md / TESTS.md round-2 findings (see FIXES.md)."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from notes_mcp import notes
from notes_mcp.server import list_notes, mcp, read_note, search_notes

_real_open = Path.open


def _short_names(folder: Path) -> dict[str, str]:
    """Map long name -> 8.3 short name for entries in ``folder`` (empty if 8.3 names are off)."""
    out = subprocess.run(["cmd", "/c", "dir", "/x", "/a", str(folder)], capture_output=True, text=True).stdout
    names = {}
    for line in out.splitlines():
        m = re.match(r"^\S+\s+\S+\s+\S+\s+(?:<DIR>|[\d,]+)\s+(\S+~\d\S*)\s+(.+)$", line)
        if m:
            names[m.group(2).strip()] = m.group(1)
    return names


@pytest.fixture
def short(notes_dir: Path) -> dict[str, str]:
    if sys.platform != "win32":
        pytest.skip("8.3 short names are Windows-only")
    names = _short_names(notes_dir)
    if ".secret.md" not in names or ".hidden" not in names:
        pytest.skip("volume has no 8.3 short names")
    return names


# ---------- finding 1: hidden notes/folders through 8.3 short names ----------


def test_short_name_of_hidden_folder_cannot_be_listed(short: dict[str, str]):
    with pytest.raises(ToolError, match="not found"):
        list_notes(short[".hidden"])


@pytest.mark.anyio
async def test_short_names_refused_over_mcp(short: dict[str, str]):
    async with Client(mcp) as c:
        lst = await c.call_tool("list_notes", {"subfolder": short[".hidden"]})
        assert lst.is_error, lst.structured_content
        for p in (short[".secret.md"], f"{short['.hidden']}/c.md"):
            rd = await c.call_tool("read_note", {"path": p})
            assert rd.is_error and "Note not found" in rd.content[0].text, rd.structured_content
            with pytest.raises(Exception):  # noqa: B017
                await c.read_resource(f"note://{p}")


def test_short_name_of_visible_note_not_accepted(notes_dir: Path):
    """Only the listed (long) names are note IDs; aliases are not found rather than silently remapped."""
    (notes_dir / "verylongnotename.md").write_text("# Long\n")
    names = _short_names(notes_dir) if sys.platform == "win32" else {}
    alias = names.get("verylongnotename.md")
    if not alias:
        pytest.skip("no 8.3 short names")
    with pytest.raises(ToolError, match="not found"):
        read_note(alias)
    assert read_note("verylongnotename.md").path == "verylongnotename.md"


@pytest.mark.parametrize("alias", [".secret.md.", ".secret.md ", "a.md.", "sub /b.markdown", "a.md::$DATA", "sub./b.markdown"])
def test_windows_name_aliases_refused(notes_dir: Path, alias: str):
    with pytest.raises(ToolError):
        read_note(alias)


def test_hidden_check_runs_on_canonical_name(notes_dir: Path, monkeypatch: pytest.MonkeyPatch):
    """Even if a typed name maps to a hidden entry, the canonical name decides."""
    monkeypatch.setattr(notes, "_canonical_parts", lambda root, parts, missing: [".secret.md"])
    with pytest.raises(ToolError, match="Hidden"):
        read_note("anything.md")


# ---------- finding 2: canonical paths from list_notes(subfolder=...) ----------


def test_list_subfolder_returns_canonical_paths(notes_dir: Path):
    if not (notes_dir / "SUB").is_dir():
        pytest.skip("case-sensitive filesystem")
    assert [n.path for n in list_notes("SUB").notes] == ["sub/b.markdown"]
    assert [n.path for n in list_notes("sub").notes] == ["sub/b.markdown"]


# ---------- finding 3: file growing between stat() and read ----------


def test_note_growing_after_stat_is_refused(notes_dir: Path, monkeypatch: pytest.MonkeyPatch):
    big = notes_dir / "grow.md"
    big.write_text("small\n")

    def open_(self: Path, *args, **kwargs):
        if self.name == "grow.md" and "b" in (args[0] if args else kwargs.get("mode", "r")) and "w" not in str(args):
            with _real_open(self, "wb") as fh:  # the file grows after stat() said 6 bytes
                fh.write(b"x" * (notes.MAX_NOTE_BYTES + 10))
        return _real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_)
    with pytest.raises(ToolError, match="1 MB"):
        read_note("grow.md")


def test_read_text_reads_at_most_limit_plus_one(notes_dir: Path):
    (notes_dir / "ten.md").write_bytes(b"0123456789")
    nf = notes.resolve_note(notes.notes_root(), "ten.md")
    assert notes.read_text(nf, limit=10) == "0123456789"
    with pytest.raises(notes.NotesError):
        notes.read_text(nf, limit=9)


# ---------- finding 4: line numbers use CRLF / CR / LF only ----------


def test_search_line_numbers_ignore_form_feed_and_unicode_separators(notes_dir: Path):
    (notes_dir / "ff.md").write_text("one\x0cstill one same\x85line\nkiwi\r\nx\rkiwi\n", encoding="utf-8", newline="")
    hit = search_notes("kiwi").results[0]
    assert [(m.line, m.text) for m in hit.matches] == [(2, "kiwi"), (4, "kiwi")]


def test_title_line_rules_match(notes_dir: Path):
    text = "intro\x0c# Not a heading\n# Real\n"
    (notes_dir / "t.md").write_text(text, encoding="utf-8", newline="")
    nf = notes.resolve_note(notes.notes_root(), "t.md")
    assert notes.note_title(text, "t.md") == notes.read_title(nf) == "Real"
    assert notes.split_lines("a\r\nb\rc\nd\x0ce\n") == ["a", "b", "c", "d\x0ce"]
