"""AC 26-32: the real pwsh back end on this PC (skipped where Windows or pwsh is missing)."""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import subprocess
import time

import pytest
from mcp import Client

from conftest import LIVE, PROJECT, PWSH, build_disk_fixture, live
from windows_admin_mcp.policy import READ_ONLY, Policy
from windows_admin_mcp.server import build_server

pytestmark = live

SOURCES = {"HKCU_Run", "HKLM_Run", "HKLM_Run32", "HKCU_RunOnce", "HKLM_RunOnce", "Startup_User", "Startup_Common"}


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


async def call(server, tool, args):
    async with Client(server) as c:
        r = await c.call_tool(tool, args)
    assert not r.is_error, r.content
    return r.structured_content


def pwsh(code: str) -> str:
    out = subprocess.run(
        [PWSH, "-NoProfile", "-NonInteractive", "-Command", code],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return out.stdout.strip()


@pytest.mark.anyio
async def test_c26_live_services():
    server = build_server(READ_ONLY)
    sc = await call(server, "list_services", {"limit": 5})
    assert sc["status"] in ("ok", "truncated") and len(sc["items"]) == 5 and sc["total"] > 50
    sc = await call(server, "list_services", {"name_contains": "spooler"})
    assert "Spooler" in [i["name"] for i in sc["items"]]


@pytest.mark.anyio
async def test_c27_live_events():
    server = build_server(READ_ONLY)
    sc = await call(
        server,
        "query_event_log",
        {"log": "System", "levels": ["critical", "error", "warning", "information"], "since_hours": 720, "limit": 5},
    )
    assert sc["status"] in ("ok", "truncated") and len(sc["items"]) <= 5
    times = [i["time_created"] for i in sc["items"]]
    assert all(t.endswith("Z") and len(t) == 20 for t in times)
    assert times == sorted(times, reverse=True)
    sc = await call(server, "query_event_log", {"log": "No-Such-Log-xyz"})
    assert sc["status"] == "not_found"


@pytest.mark.anyio
@pytest.mark.skipif(LIVE and is_admin(), reason="elevated session can read Security")
async def test_c27_live_security_log_access_denied():
    sc = await call(build_server(READ_ONLY), "query_event_log", {"log": "Security"})
    assert sc["status"] == "access_denied"
    assert sc["items"] == []


@pytest.mark.anyio
async def test_c28_live_startup_and_updates():
    server = build_server(READ_ONLY)
    sc = await call(server, "list_startup_items", {})
    assert sc["status"] in ("ok", "truncated")
    assert all(i["source"] in SOURCES for i in sc["items"])
    assert set(sc["skipped_sources"]) <= SOURCES
    sc = await call(server, "list_installed_updates", {"limit": 3})
    assert len(sc["items"]) == 3 and sc["total"] > 3
    assert all(i["title"] for i in sc["items"])


def test_c16_live_enabled_byte_rule():
    common = (PROJECT / "scripts" / "ps" / "_common.ps1").as_posix()
    out = pwsh(
        f". '{common}'; "
        "@((Test-ApprovedEnabled ([byte[]](3,0,0))), (Test-ApprovedEnabled ([byte[]](2,0))), "
        "(Test-ApprovedEnabled ([byte[]](6))), (Test-ApprovedEnabled $null)) -join ','"
    )
    assert out == "False,True,True,True"


@pytest.mark.anyio
async def test_c29_live_disk_usage_hand_checked(tmp_path):
    root = build_disk_fixture(tmp_path / "fx")
    server = build_server(READ_ONLY)
    sc = await call(server, "disk_usage", {"path": str(root), "top": 2})
    assert sc["status"] == "ok"
    assert [i["name"] for i in sc["items"]] == ["big", ".hidden"]
    big = sc["items"][0]
    assert (big["bytes"], big["files"], big["percent"], big["size"]) == (500, 2, 74.6, "500 B")
    assert sc["total_bytes"] == 670

    sc = await call(server, "disk_usage", {"path": str(root), "top": 200, "include_root_files": True})
    rows = {i["name"]: i for i in sc["items"]}
    assert len(sc["items"]) == 7
    assert rows["<root files>"]["bytes"] == 7
    assert rows["big"]["percent"] == 73.9


@pytest.mark.anyio
async def test_c30_live_unreadable_subfolder(tmp_path):
    root = tmp_path / "acl"
    locked = root / "locked"
    (locked / "inner").mkdir(parents=True)
    (locked / "inner" / "f.bin").write_bytes(b"x" * 10)
    (root / "open").mkdir()
    (root / "open" / "g.bin").write_bytes(b"y" * 5)
    user = os.environ.get("USERNAME", "")
    if subprocess.run(["icacls", str(locked), "/deny", f"{user}:(OI)(CI)(RX)"], capture_output=True).returncode:
        pytest.skip("icacls deny failed")
    try:
        try:
            list(locked.iterdir())
            pytest.skip("deny ACL not effective (admin?)")
        except OSError:
            pass
        sc = await call(build_server(READ_ONLY), "disk_usage", {"path": str(root)})
        assert sc["status"] == "ok"
        rows = {i["name"]: i for i in sc["items"]}
        assert rows["locked"]["errors"] >= 1
        assert rows["open"]["bytes"] == 5
    finally:
        subprocess.run(["icacls", str(locked), "/remove:d", user], capture_output=True)


def _spooler_pid() -> int:
    return int(pwsh("(Get-CimInstance Win32_Service -Filter \"Name='Spooler'\").ProcessId"))


@pytest.mark.anyio
async def test_c31_live_restart_dry_run_does_not_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    policy = Policy.model_validate({"version": 1, "allow": [{"action": "restart_service", "targets": ["Spooler"]}]})
    state = pwsh("(Get-Service Spooler).Status.ToString().ToLowerInvariant()")
    pid_before = _spooler_pid()
    sc = await call(build_server(policy), "restart_service", {"name": "Spooler"})
    assert sc["status"] == "dry_run"
    assert sc["before"] == state and sc["after"] == "running"
    assert _spooler_pid() == pid_before
    line = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["status"] == "dry_run"


@pytest.mark.anyio
async def test_live_startup_action_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    policy = Policy.model_validate(
        {"version": 1, "allow": [{"action": "set_startup_item_enabled",
                                  "targets": ["HKCU_RunOnce:x", "HKCU_Run:wamcp-missing-item"]}]}
    )
    server = build_server(policy)
    sc = await call(server, "set_startup_item_enabled", {"item_id": "HKCU_RunOnce:x", "enabled": False})
    assert sc["status"] == "unsupported"
    sc = await call(server, "set_startup_item_enabled", {"item_id": "HKCU_Run:wamcp-missing-item", "enabled": False})
    assert sc["status"] == "not_found"


RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def _approved_bytes(name: str) -> bytes:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as k:
        return bytes(winreg.QueryValueEx(k, name)[0])


@pytest.mark.anyio
@pytest.mark.skipif(os.environ.get("WINDOWS_ADMIN_MCP_LIVE_WRITES") != "1", reason="set WINDOWS_ADMIN_MCP_LIVE_WRITES=1")
async def test_c32_live_write_startup_toggle(tmp_path, monkeypatch):
    import winreg

    name = f"wamcp-test-{secrets.token_hex(4)}"
    item_id = f"HKCU_Run:{name}"
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    policy = Policy.model_validate({"version": 1, "allow": [{"action": "set_startup_item_enabled", "targets": [item_id]}]})
    server = build_server(policy)
    run_sub = RUN_KEY.split("\\", 1)[1]
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_sub, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, '"C:\\Windows\\System32\\cmd.exe" /c rem')
    try:
        sc = await call(server, "set_startup_item_enabled", {"item_id": item_id, "enabled": False, "dry_run": False})
        assert sc["status"] == "ok" and sc["after"] == "disabled"
        listed = await call(server, "list_startup_items", {"limit": 200})
        assert {i["id"]: i for i in listed["items"]}[item_id]["enabled"] is False
        b = _approved_bytes(name)
        assert len(b) == 12 and b[0] == 3 and b[1:4] == b"\0\0\0"
        filetime = int.from_bytes(b[4:12], "little")
        assert abs(filetime - (time.time() + 11644473600) * 10**7) < 60 * 10**7

        sc = await call(server, "set_startup_item_enabled", {"item_id": item_id, "enabled": True, "dry_run": False})
        assert sc["status"] == "ok" and sc["after"] == "enabled"
        assert _approved_bytes(name) == bytes([2] + [0] * 11)
    finally:
        for sub in (run_sub, APPROVED_KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            except OSError:
                pass


def test_scripts_parse_cleanly():
    """Every back-end script is valid PowerShell (parser errors would only show at run time)."""
    scripts = sorted((PROJECT / "scripts" / "ps").glob("*.ps1"))
    assert len(scripts) == 8
    paths = ",".join(f"'{p.as_posix()}'" for p in scripts)
    out = pwsh(
        f"foreach ($f in @({paths})) {{ $e = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$e); "
        "if ($e) { \"${f}: $($e[0].Message)\" } }"
    )
    assert out == "", out

