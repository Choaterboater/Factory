import ctypes
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
FAKE = HERE / "fakes" / "fake_server.py"
FIXTURES = HERE / "fixtures"
NOTES_MCP = Path(__file__).resolve().parents[2] / "notes-mcp"
ROW_RE = re.compile(r"^(PASS|FAIL|WARN|SKIP)  (\S+)\s+(.*)$")


def fake_cmd(mode: str, *extra: str) -> list[str]:
    return [sys.executable, str(FAKE), mode, *extra]


def by_name(rows):
    return {r.name: r for r in rows}


def parse_table(stdout: str) -> dict[str, tuple[str, str]]:
    """Map check name -> (status, first detail line), preserving order."""
    out: dict[str, tuple[str, str]] = {}
    for line in stdout.splitlines():
        m = ROW_RE.match(line)
        if m:
            out[m.group(2)] = (m.group(1), m.group(3))
    return out


def run_cli(*args: str, env: dict[str, str] | None = None, timeout: float = 300):
    return subprocess.run(
        [sys.executable, "-m", "mcp_pack_check_packaging", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
        cwd=str(PROJECT_ROOT),
    )


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A zombie still answers kill(0); treat it as gone if waitpid reaps it or it isn't our child.
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True
