"""Shared fixtures: a private copy of the fixture tree and an in-process CLI runner."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from ai_history_search_your import cli

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "projects"
S1 = "11111111-1111-4111-8111-111111111111"
S2 = "22222222-2222-4222-8222-222222222222"
S3 = "33333333-3333-4333-8333-333333333333"
S4 = "44444444-4444-4444-8444-444444444444"


@dataclass
class Result:
    code: int
    out: str
    err: str

    def json(self) -> Any:
        return json.loads(self.out)  # one document, nothing else on stdout


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Never touch the real ~/.claude or the real default DB."""
    for var in ("AI_HISTORY_ROOT", "AI_HISTORY_DB", "AI_HISTORY_EXCLUDE_SESSION"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    dest = tmp_path / "root"
    shutil.copytree(FIXTURE_ROOT, dest)  # copy2 keeps mtimes
    return dest


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db" / "index.db"


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]):
    def _run(*argv: str) -> Result:
        capsys.readouterr()
        code = cli.main(list(argv))
        captured = capsys.readouterr()
        return Result(code, captured.out, captured.err)

    return _run


@pytest.fixture
def indexed(run, root: Path, db: Path):
    """Fresh index of the fixture copy; returns a runner that adds `--db` to query commands."""
    res = run("index", "--root", str(root), "--db", str(db), "--json")
    assert res.code == 0, res.err

    def _q(*argv: str) -> Result:
        return run(*argv, "--db", str(db))

    _q.fresh = res  # type: ignore[attr-defined]
    return _q
