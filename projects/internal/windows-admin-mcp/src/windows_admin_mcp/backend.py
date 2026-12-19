"""Run one PowerShell back-end script and return its JSON envelope (never raises).

Contract (SPEC "Back-end contract"): parameters go in as ONE JSON object on stdin, never on the
command line; the script writes one JSON envelope line; we parse the last non-empty stdout line.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from windows_admin_mcp.sanitize import clean

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

_PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = Path(__file__).resolve().parents[2]

TIMEOUTS = {
    "services.ps1": 30,
    "events.ps1": 60,
    "startup.ps1": 30,
    "updates.ps1": 90,
    "disk_usage.ps1": 120,
    "service_action.ps1": 60,
    "startup_action.ps1": 30,
}

SCRIPT_STATUSES = {"ok", "access_denied", "not_found", "unsupported"}


def scripts_dir() -> Path:
    """Folder holding the ``*.ps1`` back end (bundled copy in a wheel, else ``<project>/scripts/ps``)."""
    bundled = _PACKAGE_DIR / "ps"
    if (bundled / "_common.ps1").is_file():
        return bundled
    return PROJECT_DIR / "scripts" / "ps"


def find_pwsh() -> str | None:
    configured = os.environ.get("WINDOWS_ADMIN_MCP_PWSH")
    if configured:
        return configured if Path(configured).is_file() else None
    return shutil.which("pwsh")


def _fail(status: str, message: str) -> dict[str, Any]:
    return {"status": status, "message": message}


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    # Real platform check (not IS_WINDOWS, which tests patch): taskkill also ends child processes.
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
    proc.kill()


def _run(argv: list[str], stdin: bytes, timeout: float) -> tuple[int, bytes, bytes]:
    """Spawn the process, feed stdin, wait. Raises TimeoutExpired / OSError."""
    env = {**os.environ, "NO_COLOR": "1"}
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        creationflags=creationflags,
    )
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        raise
    return proc.returncode, out, err


def run_ps(script: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
    """Run ``scripts/ps/<script>`` with ``params`` on stdin and return the envelope dict.

    Always returns a dict with a ``status`` key: a script status (``ok``, ``access_denied``,
    ``not_found``, ``unsupported``) or one of ``unsupported_os``, ``backend_missing``, ``timeout``,
    ``backend_error``.
    """
    if not IS_WINDOWS:
        return _fail("unsupported_os", "windows-admin-mcp only works on Windows.")
    pwsh = find_pwsh()
    if not pwsh:
        return _fail(
            "backend_missing",
            "PowerShell 7 (pwsh) was not found; install it or set WINDOWS_ADMIN_MCP_PWSH.",
        )
    limit = timeout if timeout is not None else TIMEOUTS.get(script, 60)
    argv = [
        pwsh,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(scripts_dir() / script),
    ]
    payload = json.dumps(params).encode("utf-8")
    try:
        code, out, err = _run(argv, payload, limit)
    except subprocess.TimeoutExpired:
        return _fail("timeout", f"{script} did not finish within {limit:g} seconds.")
    except OSError as exc:
        return _fail("backend_missing", f"Could not start pwsh: {clean(str(exc), 300)}")

    stderr_text = clean(err.decode("utf-8", errors="replace").strip(), 300)
    lines = [ln for ln in out.decode("utf-8", errors="replace").splitlines() if ln.strip()]
    envelope: Any = None
    if lines:
        try:
            envelope = json.loads(lines[-1])
        except ValueError:
            envelope = None
    if not isinstance(envelope, dict) or not isinstance(envelope.get("status"), str):
        log.warning("%s gave no envelope (exit %s): %s", script, code, stderr_text)
        return _fail(
            "backend_error",
            stderr_text or f"{script} exited with code {code} and no JSON result.",
        )
    if envelope["status"] not in SCRIPT_STATUSES:
        message = envelope.get("message") or stderr_text or "back-end script failed"
        return _fail("backend_error", clean(str(message), 300))
    return envelope
