"""Regression tests for REVIEW.md round 4/5 (see FIXES.md round 4).

The junction-loop finding itself is covered by the two ``test_*junction_loop*`` tests in
``test_acceptance.py``. These cover the loop guard on every OS and the non-blocking ``strip()`` note.
"""

from pathlib import Path

import pytest

from notes_mcp import notes

LSEP = " "  # Unicode LINE SEPARATOR: whitespace for str.strip(), but a legal file-name character


def test_folder_reached_twice_is_walked_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Fake a loop on any OS: make ``sub`` resolve to the root, as a junction back to the root would."""
    root = tmp_path.resolve()
    (root / "a.md").write_text("# A\n", encoding="utf-8")
    (root / "sub").mkdir()
    # If the guard did not skip "sub" it would list this note (with a real loop: list a.md again).
    (root / "sub" / "b.md").write_text("# B\n", encoding="utf-8")
    real = notes._real_key

    def fake(folder: Path) -> str:
        return real(root) if Path(folder).name == "sub" else real(folder)

    monkeypatch.setattr(notes, "_real_key", fake)
    assert [n.path for n in notes.iter_notes(root)] == ["a.md"]


def test_resolve_note_keeps_unicode_whitespace(tmp_path: Path):
    root = tmp_path.resolve()
    name = f"{LSEP}odd{LSEP}.md"
    try:
        (root / name).write_text("# Odd\n", encoding="utf-8")
    except OSError:
        pytest.skip("filesystem refuses U+2028 in file names")
    listed = [n.path for n in notes.iter_notes(root)]
    assert listed == [name]
    assert notes.resolve_note(root, name).path == name


def test_resolve_note_still_trims_ascii_whitespace(tmp_path: Path):
    root = tmp_path.resolve()
    (root / "a.md").write_text("# A\n", encoding="utf-8")
    assert notes.resolve_note(root, " \ta.md\r\n").path == "a.md"
    with pytest.raises(notes.NotesError, match="empty"):
        notes.resolve_note(root, " \t\r\n")
