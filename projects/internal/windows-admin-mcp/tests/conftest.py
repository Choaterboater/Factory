"""Shared test helpers: a fake back end (patched over backend.run_ps), JSON fixtures, a fake pwsh."""

from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from windows_admin_mcp import backend

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).resolve().parents[1]

PWSH = shutil.which("pwsh")
LIVE = sys.platform == "win32" and PWSH is not None
live = pytest.mark.skipif(not LIVE, reason="needs Windows and pwsh")


@pytest.fixture
def anyio_backend():
    return "asyncio"


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeBackend:
    """Stands in for backend.run_ps: returns canned envelopes and records every call."""

    def __init__(self, envelopes: dict[str, Any] | None = None):
        self.envelopes: dict[str, Any] = dict(envelopes or {})
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, script: str, params: dict[str, Any], timeout: float | None = None):
        self.calls.append((script, json.loads(json.dumps(params))))
        env = self.envelopes.get(script, {"status": "ok", "items": []})
        return env(params) if callable(env) else json.loads(json.dumps(env))


@pytest.fixture
def fake(monkeypatch) -> FakeBackend:
    fb = FakeBackend()
    monkeypatch.setattr(backend, "run_ps", fb)
    return fb


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in (
        "WINDOWS_ADMIN_MCP_POLICY",
        "WINDOWS_ADMIN_MCP_AUDIT_LOG",
        "WINDOWS_ADMIN_MCP_PWSH",
        "WINDOWS_ADMIN_MCP_DISK_REPORT",
        "WINDOWS_ADMIN_MCP_DISK_ROOTS",
        "WINDOWS_ADMIN_MCP_MAX_CHARS",
    ):
        monkeypatch.delenv(var, raising=False)


FAKE_PWSH_PY = textwrap.dedent(
    """
    import json, os, sys, time
    data = sys.stdin.buffer.read().decode("utf-8")
    with open(os.environ["FAKE_PWSH_LOG"], "w", encoding="utf-8") as fh:
        json.dump({"argv": sys.argv[1:], "stdin": data}, fh)
    mode = os.environ.get("FAKE_PWSH_MODE", "ok")
    if mode == "warning":
        print("WARNING: x")
        print(json.dumps({"status": "ok", "items": [{"name": "w"}]}))
    elif mode == "notjson":
        print("not json")
    elif mode == "sleep":
        time.sleep(30)
    elif mode == "error":
        print(json.dumps({"status": "error", "message": "boom"}))
    else:
        print(json.dumps({"status": "ok", "items": []}))
    """
)


def make_fake_pwsh(folder: Path) -> Path:
    """Write an executable 'pwsh' that runs FAKE_PWSH_PY with the current Python."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "fake_pwsh.py"
    script.write_text(FAKE_PWSH_PY, encoding="utf-8")
    if os.name == "nt":
        exe = folder / "pwsh.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = folder / "pwsh"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def build_disk_fixture(root: Path) -> Path:
    """disk-report's verified fixture (SPEC hand-checked values)."""
    files = {
        "big/a.bin": 300,
        "big/nested/b.bin": 200,
        ".hidden/d.bin": 100,
        "small/c.bin": 50,
        "tie-b/x.bin": 10,
        "tie-a/y.bin": 10,
        "root.txt": 7,
    }
    for rel, size in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
    (root / "empty").mkdir(parents=True, exist_ok=True)
    return root
