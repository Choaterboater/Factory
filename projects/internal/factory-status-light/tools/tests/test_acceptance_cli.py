"""Sentinel's acceptance tests for tools/status_bridge.py, black-box through the command line.

They need no knowledge of the bridge's internal API: a local HTTP server plays /api/status and the
bridge runs as `--once --dry-run --url ...`, so stdout is the line it would send (SPEC criteria 20-24,
28, 29). Criteria 25-27 (fake serial port, backoff) need the bridge's injection points and live in the
builder's tools/tests/test_status_bridge.py.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from conftest import assert_protocol_line

BRIDGE = Path(__file__).resolve().parents[1] / "status_bridge.py"


def run_bridge(*args: str, env: dict | None = None, timeout: float = 20) -> subprocess.CompletedProcess:
    full_env = {k: v for k, v in os.environ.items() if k != "STATUS_LIGHT_PORT"}
    full_env.update(env or {})
    return subprocess.run([sys.executable, "-I", str(BRIDGE), *args], capture_output=True, text=True,
                          timeout=timeout, env=full_env)


class FakeDashboard:
    """Serves one fixed body (bytes) with one status code at /api/status."""

    def __init__(self, body: bytes, code: int = 200):
        outer = self
        self.body, self.code = body, code

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(outer.code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/status"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def iso(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def status(**over):
    base = {"paused": False, "heartbeat": iso(10), "agents": [], "board": {"running": 0, "failed": 0}}
    base.update(over)
    return base


def line_for(payload, code: int = 200) -> subprocess.CompletedProcess:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    dash = FakeDashboard(body, code)
    try:
        r = run_bridge("--once", "--dry-run", "--url", dash.url)
    finally:
        dash.close()
    if r.stdout:  # release 2, criterion 19: every printed line is a 5-field protocol line
        assert_protocol_line(r.stdout)  # text mode has already turned "\r\n" into "\n"
    return r


def fields(stdout: str) -> dict:
    lines = [l for l in stdout.splitlines() if l.strip()]
    assert len(lines) == 1, f"expected one line, got {stdout!r}"
    words = lines[0].split()
    assert words[0] == "S", lines[0]
    return dict(w.split("=", 1) for w in words[1:])


def test_bridge_script_exists():
    assert BRIDGE.is_file(), f"{BRIDGE} does not exist"


def test_requirements_pin_pyserial_and_pytest():  # criterion 32
    req = BRIDGE.parent / "requirements.txt"
    assert req.is_file(), f"{req} does not exist"
    names = {l.split("==")[0].split(">=")[0].strip().lower() for l in req.read_text().splitlines()
             if l.strip() and not l.startswith("#")}
    assert {"pyserial", "pytest"} <= names


def test_c20_board_failed_ignored_exact_line():
    r = line_for(status(board={"running": 0, "failed": 7}))
    assert r.returncode == 0, r.stderr
    assert r.stdout == "S running=0 paused=0 failed=0 daemon=1 blocked=0 count=0\n"


def test_c21_running_from_board_or_agent():
    assert fields(line_for(status(board={"running": 1, "failed": 0})).stdout)["running"] == "1"
    r = line_for(status(agents=[{"name": "volt", "status": "idle"}, {"name": "x", "status": "running"}]))
    assert fields(r.stdout)["running"] == "1"
    assert fields(line_for(status(agents=[{"name": "volt", "status": "idle"}])).stdout)["running"] == "0"


def test_c20_paused_true_gives_paused_1():
    assert fields(line_for(status(paused=True)).stdout)["paused"] == "1"


@pytest.mark.parametrize("last, want", [({"status": "failed"}, "1"), ({"status": "done"}, "0"), (None, "0")])
def test_c22_failed_from_last_finished_only(last, want):
    payload = status(board={"running": 0, "failed": 3})
    if last is not None:
        payload["last_finished"] = last
    assert fields(line_for(payload).stdout)["failed"] == want


@pytest.mark.parametrize("hb, want", [(119, "1"), (121, "0"), ("MISSING", "0"), (None, "0"), ("garbage", "0")])
def test_c23_daemon_from_heartbeat_age(hb, want):
    payload = status()
    if hb == "MISSING":
        del payload["heartbeat"]
    else:
        # ages are turned into timestamps here, not at collection time, so slow runs don't age them;
        # 119 s minus a small margin covers the bridge's own start-up time
        payload["heartbeat"] = iso(hb - 2 if hb == 119 else hb) if isinstance(hb, int) else hb
    assert fields(line_for(payload).stdout)["daemon"] == want


@pytest.mark.parametrize("body, code", [(b"{not json", 200), (b'{"paused": false}', 500), (b"", 200)])
def test_c24_bad_response_prints_nothing(body, code):
    r = line_for(body, code)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_c28_unreachable_dashboard_prints_nothing():
    r = run_bridge("--once", "--dry-run", "--url", "http://127.0.0.1:9/nothing")
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_c28_help_lists_options():
    r = run_bridge("--help")
    assert r.returncode == 0
    for opt in ("--port", "--url", "--interval", "--once", "--dry-run"):
        assert opt in r.stdout


def test_c29_missing_port_exits_2():
    r = run_bridge()
    assert r.returncode == 2
    assert "--port" in r.stderr


def test_c29_env_port_satisfies_requirement_with_dry_run_once():
    """STATUS_LIGHT_PORT counts as --port; with --dry-run --once nothing is opened."""
    r = run_bridge("--once", "--dry-run", "--url", "http://127.0.0.1:9/nothing", env={"STATUS_LIGHT_PORT": "COM99"})
    assert r.returncode == 0, r.stderr
