"""Sentinel round 7 checks of Patch's round-5 alias fix in ``iter_notes`` (F2 / F4, AC4 / AC10).

SPEC: a note is a regular, non-hidden Markdown file under NOTES_DIR (recursive), listed once under
its own path. Aliases (directory symlinks / NTFS junctions) must not hide, rename or duplicate real
folders, must not loop, and the start path (NOTES_DIR or ``subfolder``) may itself be an alias.
Every walk runs in a subprocess with a timeout so a loop fails the test instead of hanging the run.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
WIN = sys.platform == "win32"


def _junction(link: Path, target: Path) -> bool:
    res = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return res.returncode == 0


def _symlink(link: Path, target: Path) -> bool:
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        return False
    return True


def _alias(kind: str, link: Path, target: Path) -> None:
    ok = _junction(link, target) if kind == "junction" else _symlink(link, target)
    if not ok:
        pytest.skip(f"cannot create {kind}")


KINDS = ["symlink"] + (["junction"] if WIN else [])

_PROBE = (
    "import json, sys; from notes_mcp.server import list_notes, search_notes; "
    "l = list_notes(subfolder=sys.argv[1]); s = search_notes('apple', max_results=100); "
    "print(json.dumps({'paths': [n.path for n in l.notes], 'count': l.count, "
    "'hits': sorted(h.path for h in s.results)}))"
)


def _probe(notes_dir: Path | str, subfolder: str = "", timeout: float = 30) -> dict:
    env = {**os.environ, "NOTES_DIR": str(notes_dir)}
    try:
        res = subprocess.run(
            [sys.executable, "-c", _PROBE, subfolder],
            capture_output=True, text=True, env=env, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"walk did not finish within {timeout}s")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    (root / "sub" / "deep").mkdir(parents=True)
    (root / "zeta").mkdir()
    (root / ".private").mkdir()
    (root / "a.md").write_text("# A\napple\n", encoding="utf-8")
    (root / "sub" / "b.md").write_text("apple\n", encoding="utf-8")
    (root / "sub" / "deep" / "c.md").write_text("apple\n", encoding="utf-8")
    (root / "zeta" / "z.md").write_text("apple\n", encoding="utf-8")
    (root / ".private" / "secret.md").write_text("apple\n", encoding="utf-8")
    return root


REAL = ["a.md", "sub/b.md", "sub/deep/c.md", "zeta/z.md"]


@pytest.mark.parametrize("kind", KINDS)
def test_listing_through_alias_subfolder_keeps_nested_folders_any_kind(tmp_path: Path, kind: str):
    root = _tree(tmp_path)
    _alias(kind, root / "aaa", root / "sub")
    out = _probe(root, "aaa")
    assert out["paths"] == ["aaa/b.md", "aaa/deep/c.md"], out
    full = _probe(root)
    assert full["paths"] == REAL and full["hits"] == REAL, full


@pytest.mark.parametrize("kind", KINDS)
def test_notes_dir_given_through_an_alias(tmp_path: Path, kind: str):
    root = _tree(tmp_path)
    link = tmp_path / "link-to-notes"
    _alias(kind, link, root)
    out = _probe(link)
    assert out["paths"] == REAL and out["hits"] == REAL, out


@pytest.mark.skipif(not WIN, reason="case-insensitive paths are a Windows default")
def test_notes_dir_given_in_other_case_or_short_name(tmp_path: Path):
    root = _tree(tmp_path)
    for variant in (str(root).upper(), str(root).lower()):
        out = _probe(variant)
        assert out["paths"] == REAL and out["hits"] == REAL, (variant, out)
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.kernel32.GetShortPathNameW(str(root), buf, 1024) and buf.value != str(root):
        out = _probe(buf.value)
        assert out["paths"] == REAL and out["hits"] == REAL, (buf.value, out)


@pytest.mark.parametrize("kind", KINDS)
def test_nested_aliases_before_and_after_targets(tmp_path: Path, kind: str):
    root = _tree(tmp_path)
    _alias(kind, root / "sub" / "aa", root / "zeta")  # nested alias sorting before nothing related
    _alias(kind, root / "zz", root / "sub")  # alias sorting after its target
    _alias(kind, root / "sub" / "deep" / "up", root)  # loop back to root from depth 2
    out = _probe(root)
    assert out["paths"] == REAL and out["hits"] == REAL, out


@pytest.mark.parametrize("kind", KINDS)
def test_alias_to_hidden_folder_is_not_listed_or_searched(tmp_path: Path, kind: str):
    root = _tree(tmp_path)
    _alias(kind, root / "pub", root / ".private")
    out = _probe(root)
    assert out["paths"] == REAL and out["hits"] == REAL, out


# Randomised layouts: real folders (some hidden) with notes, plus aliases of every kind pointing at
# random real folders (ancestors, siblings, hidden ones, root). Invariant: the listing and the search
# hits are exactly the notes in non-hidden real folders, each once, under their real path.
_NAMES = ["a", "b", "m", "z", ".h", "Sub", "aa", "zz"]


def _build(base: Path, seed: int, kinds: list[str]) -> tuple[Path, list[str]]:
    rng = random.Random(seed)
    root = base / f"t{seed}"
    root.mkdir()
    dirs = [root]
    for _ in range(rng.randint(1, 6)):
        parent = rng.choice(dirs)
        name = rng.choice(_NAMES)
        d = parent / name
        if d.exists():
            continue
        d.mkdir()
        dirs.append(d)
    expected = []
    for i, d in enumerate(dirs):
        if rng.random() < 0.8:
            (d / f"n{i}.md").write_text("apple\n", encoding="utf-8")
            rel = (d / f"n{i}.md").relative_to(root).as_posix()
            if not any(p.startswith(".") for p in rel.split("/")):
                expected.append(rel)
    for j in range(rng.randint(1, 4)):
        parent, target = rng.choice(dirs), rng.choice(dirs)
        link = parent / rng.choice(["a0", "zz9", "m5", f"l{j}"])
        if link.exists() or link.is_symlink():
            continue
        kind = rng.choice(kinds)
        (_junction(link, target) if kind == "junction" else _symlink(link, target))
    return root, sorted(expected)


def _fuzz(base: str, seeds: int) -> None:
    from notes_mcp.server import list_notes, search_notes

    kinds = ["symlink"] + (["junction"] if WIN else [])
    bad = []
    for seed in range(seeds):
        root, expected = _build(Path(base), seed, kinds)
        os.environ["NOTES_DIR"] = str(root)
        got = [n.path for n in list_notes().notes]
        hits = sorted(h.path for h in search_notes("apple", max_results=100).results)
        if got != expected or hits != expected:
            bad.append({"seed": seed, "expected": expected, "listed": got, "hits": hits})
    print(json.dumps(bad))


def test_random_alias_layouts_match_real_notes(tmp_path: Path):
    if not _symlink(tmp_path / "probe-link", tmp_path):
        pytest.skip("symlinks not permitted")
    code = f"import sys; sys.path.insert(0, {str(HERE)!r}); import test_fixes_round5_sentinel as t; t._fuzz(sys.argv[1], 150)"
    try:
        res = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=240
        )
    except subprocess.TimeoutExpired:
        pytest.fail("random alias layouts: walk did not finish (loop?)")
    assert res.returncode == 0, res.stderr
    bad = json.loads(res.stdout.strip().splitlines()[-1])
    assert not bad, json.dumps(bad[:3], indent=1)
