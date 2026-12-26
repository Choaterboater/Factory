"""Fresh-venv install helpers. Each is small so tests can monkeypatch it."""

from __future__ import annotations

import os
import subprocess
import sys
import venv
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PipResult:
    returncode: int
    stderr: str


def venv_python(venv_dir: Path) -> Path:
    if sys.platform == "win32":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def make_venv(venv_dir: Path) -> Path:
    """Create a venv with pip at `venv_dir`; return its interpreter path."""
    venv.EnvBuilder(with_pip=True, clear=True).create(str(venv_dir))
    return venv_python(venv_dir)


def pip_install(python: Path, project: Path, timeout: float) -> PipResult:
    """Non-editable `pip install <project>` into the venv owning `python`."""
    env = dict(os.environ)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    try:
        proc = subprocess.run(
            [str(python), "-m", "pip", "install", "--no-input", str(project)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return PipResult(124, f"pip install did not finish within {timeout:g}s")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0 and not stderr.strip():
        stderr = proc.stdout.decode("utf-8", errors="replace")
    return PipResult(proc.returncode, stderr)


def script_path(venv_dir: Path, name: str) -> Path:
    """Where the venv's console script must be. Never looks on PATH."""
    if sys.platform == "win32":
        return venv_dir / "Scripts" / f"{name}.exe"
    return venv_dir / "bin" / name
