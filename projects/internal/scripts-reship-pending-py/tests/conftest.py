"""Fixtures: fake gh / fake factory on disk, a real temp git repo and a temp builds DB."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

BUILDS_SCHEMA = """
CREATE TABLE builds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    key         TEXT NOT NULL,
    goal        TEXT NOT NULL DEFAULT '',
    task_id     INTEGER,
    customer    TEXT,
    project     TEXT,
    kind        TEXT,
    status      TEXT NOT NULL DEFAULT 'running',  -- running|pass|fail|error
    rounds      INTEGER NOT NULL DEFAULT 0,
    dir         TEXT,
    branch      TEXT,
    pr_url      TEXT,
    merged      INTEGER NOT NULL DEFAULT 0,
    attempts    TEXT NOT NULL DEFAULT '[]',
    error       TEXT NOT NULL DEFAULT '',
    started_at  TEXT NOT NULL,
    finished_at TEXT
)
"""

FAKE_GH = """
import os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_GH_MODE", "ok") == "logged_out":
    sys.stderr.write("X Failed to log in to github.com account test (default)\\n")
    sys.exit(1)
sys.stdout.write("Logged in to github.com account test (keyring)\\n")
"""

FAKE_FACTORY_CLI = """
import json, os, sys, time
bid = sys.argv[2]
with open(os.environ["FAKE_FACTORY_LOG"], "a", encoding="utf-8") as fh:
    fh.write(bid + " " + os.environ.get("FACTORY_DB", "") + "\\n")
path = os.environ.get("FAKE_FACTORY_BEHAVIOUR", "")
spec = {}
if path and os.path.exists(path):
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh).get(bid, {})
time.sleep(spec.get("sleep", 0))
sys.stdout.write(spec.get("stdout", "build #%s: pass https://github.com/o/r/pull/%s" % (bid, bid)) + "\\n")
if spec.get("stderr"):
    sys.stderr.write(spec["stderr"] + "\\n")
sys.exit(spec.get("exit", 0))
"""


def make_exe(bin_dir: Path, name: str, source: str) -> Path:
    """Write a Python-backed executable named `name` into bin_dir (gh.cmd on Windows)."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / f"{name}.py"
    script.write_text(textwrap.dedent(source), encoding="utf-8")
    if os.name == "nt":
        exe = bin_dir / f"{name}.cmd"
        exe.write_text(f'@"{sys.executable}" "%~dp0{name}.py" %*\r\n', encoding="utf-8")
    else:
        exe = bin_dir / name
        exe.write_text(f"#!{sys.executable}\n" + script.read_text(encoding="utf-8"), encoding="utf-8")
        exe.chmod(0o755)
    return exe


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    return out.stdout


class Env:
    """Everything one test needs: repo, db, logs and helpers."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self.tmp = tmp_path
        self.repo = tmp_path / "repo"
        self.bin = tmp_path / "bin"
        self.gh_log = tmp_path / "gh.log"
        self.factory_log = tmp_path / "factory.log"
        self.behaviour = tmp_path / "behaviour.json"
        self.db = tmp_path / "builds.db"
        self.monkeypatch = monkeypatch
        self._rows: list[tuple] = []

        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "README.md").write_text("base\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        pkg = self.repo / "factory"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "cli.py").write_text(textwrap.dedent(FAKE_FACTORY_CLI), encoding="utf-8")

        make_exe(self.bin, "gh", FAKE_GH)
        for p in (self.gh_log, self.factory_log):
            p.write_text("")
        monkeypatch.setenv("PATH", str(self.bin) + os.pathsep + os.environ.get("PATH", ""))
        monkeypatch.setenv("FAKE_GH_LOG", str(self.gh_log))
        monkeypatch.setenv("FAKE_FACTORY_LOG", str(self.factory_log))
        monkeypatch.setenv("FAKE_FACTORY_BEHAVIOUR", str(self.behaviour))
        monkeypatch.delenv("FACTORY_DB", raising=False)
        monkeypatch.delenv("FACTORY_HOME", raising=False)
        monkeypatch.delenv("FAKE_GH_MODE", raising=False)

    def branch(self, name: str, commits: int = 1) -> None:
        git(self.repo, "branch", name, "main")
        if commits:
            git(self.repo, "checkout", "-q", name)
            for n in range(commits):
                (self.repo / "work.txt").write_text(f"{name} {n}\n")
                git(self.repo, "add", "work.txt")
                git(self.repo, "commit", "-q", "-m", f"{name} {n}")
            git(self.repo, "checkout", "-q", "main")

    def builds(self, rows: list[tuple]) -> Path:
        """rows: (id, branch, status[, pr_url])."""
        conn = sqlite3.connect(self.db)
        conn.execute(BUILDS_SCHEMA)
        for row in rows:
            bid, branch, status = row[:3]
            pr = row[3] if len(row) > 3 else None
            conn.execute(
                "INSERT INTO builds (id, key, status, branch, pr_url, started_at) "
                "VALUES (?, ?, ?, ?, ?, '2026-12-27T00:00:00Z')",
                (bid, f"k{bid}", status, branch, pr),
            )
        conn.commit()
        conn.close()
        return self.db

    def behave(self, spec: dict) -> None:
        self.behaviour.write_text(json.dumps({str(k): v for k, v in spec.items()}))

    def args(self, *extra: str) -> list[str]:
        return ["reship", "--repo", str(self.repo), "--db", str(self.db), *extra]

    def shipped_ids(self) -> list[str]:
        return [ln.split(" ", 1)[0] for ln in self.factory_log.read_text().splitlines() if ln]

    def gh_calls(self) -> list[str]:
        return [ln for ln in self.gh_log.read_text().splitlines() if ln]


@pytest.fixture
def env(tmp_path, monkeypatch) -> Env:
    return Env(tmp_path, monkeypatch)
