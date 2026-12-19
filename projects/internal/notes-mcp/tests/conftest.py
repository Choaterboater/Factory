from pathlib import Path

import pytest

A_TEXT = "# Alpha\n\nI like apple pie.\nbanana bread is fine\nanother apple here\n"
B_TEXT = "Just text\nwith one apple\n"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def notes_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The SPEC fixture: two visible notes plus files that must be ignored."""
    root = tmp_path / "notes"
    (root / "sub").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (root / "a.md").write_bytes(A_TEXT.encode())
    (root / "sub" / "b.markdown").write_bytes(B_TEXT.encode())
    (root / "sub" / "notes.txt").write_text("apple apple apple\n")
    (root / ".hidden" / "c.md").write_text("apple\n")
    (root / ".secret.md").write_text("apple\n")
    (tmp_path / "outside.md").write_text("# Outside\napple\n")
    monkeypatch.setenv("NOTES_DIR", str(root))
    return root
