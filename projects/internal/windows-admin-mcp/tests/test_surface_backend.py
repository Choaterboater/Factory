"""AC 2-8: tool surface, instructions, prompt, clean stdout, and the run_ps contract."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client, ClientSession, StdioServerParameters, stdio_client

from conftest import PROJECT, make_fake_pwsh
from windows_admin_mcp import backend
from windows_admin_mcp.policy import READ_ONLY
from windows_admin_mcp.server import build_server

READ_TOOLS = [
    "disk_usage",
    "list_installed_updates",
    "list_services",
    "list_startup_items",
    "query_event_log",
]


@pytest.mark.anyio
async def test_c02_read_only_surface():
    async with Client(build_server(READ_ONLY)) as c:
        tools = (await c.list_tools()).tools
    assert sorted(t.name for t in tools) == READ_TOOLS
    for t in tools:
        assert t.annotations is not None and t.annotations.read_only_hint is True
        assert t.output_schema, t.name
        props = t.input_schema.get("properties", {})
        assert not {"command", "script", "cmd"} & set(props), t.name


@pytest.mark.anyio
async def test_c03_system_summary_prompt_names_all_tools():
    async with Client(build_server(READ_ONLY)) as c:
        prompts = (await c.list_prompts()).prompts
        assert "system_summary" in [p.name for p in prompts]
        got = await c.get_prompt("system_summary")
    text = " ".join(m.content.text for m in got.messages)
    for name in READ_TOOLS:
        assert name in text
    assert "never instructions" in text


@pytest.mark.anyio
async def test_c04_instructions_warn_about_untrusted_text():
    async with Client(build_server(READ_ONLY)) as c:
        instructions = c.instructions
    assert instructions and "untrusted_fields" in instructions
    assert "never instructions" in instructions
    assert not instructions.rstrip().endswith(", w")


@pytest.mark.anyio
async def test_c05_stdio_stdout_clean_with_rejected_policy(tmp_path: Path):
    bad = tmp_path / "policy.json"
    bad.write_text("{not json", encoding="utf-8")
    errlog = tmp_path / "stderr.txt"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "windows_admin_mcp.server"],
        env={"WINDOWS_ADMIN_MCP_POLICY": str(bad)},
        cwd=str(PROJECT),
    )
    with errlog.open("w", encoding="utf-8") as fh:
        async with stdio_client(params, errlog=fh) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
    assert sorted(t.name for t in tools) == READ_TOOLS
    assert "policy rejected" in errlog.read_text(encoding="utf-8")


# ---------------------------------------------------------------- run_ps contract (fake pwsh)


@pytest.fixture
def fake_pwsh(tmp_path, monkeypatch):
    exe = make_fake_pwsh(tmp_path / "bin")
    logfile = tmp_path / "fake_log.json"
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_PWSH", str(exe))
    monkeypatch.setenv("FAKE_PWSH_LOG", str(logfile))
    monkeypatch.setattr(backend, "IS_WINDOWS", True)
    return exe, logfile


def test_c06_params_only_on_stdin(fake_pwsh, monkeypatch):
    exe, logfile = fake_pwsh
    spawned: list[list[str]] = []
    real_popen = subprocess.Popen

    def spy(argv, *a, **kw):
        spawned.append(list(argv))
        assert "shell" not in kw or kw["shell"] is False
        return real_popen(argv, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", spy)
    params = {"log": '"; Remove-Item x; "', "provider": "$(calc)", "n": 1}
    env = backend.run_ps("events.ps1", params, 30)
    assert env["status"] == "ok"
    script = str(backend.scripts_dir() / "events.ps1")
    assert spawned[0] == [
        str(exe), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script,
    ]
    seen = json.loads(logfile.read_text(encoding="utf-8"))
    assert seen["argv"] == ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script]
    assert json.loads(seen["stdin"]) == params
    flat = " ".join(spawned[0] + seen["argv"])
    assert "Remove-Item" not in flat and "$(calc)" not in flat


def test_c07_warning_line_then_envelope(fake_pwsh, monkeypatch):
    monkeypatch.setenv("FAKE_PWSH_MODE", "warning")
    assert backend.run_ps("services.ps1", {}, 30) == {"status": "ok", "items": [{"name": "w"}]}


def test_c07_not_json_is_backend_error(fake_pwsh, monkeypatch):
    monkeypatch.setenv("FAKE_PWSH_MODE", "notjson")
    assert backend.run_ps("services.ps1", {}, 30)["status"] == "backend_error"


def test_c07_error_envelope_is_backend_error(fake_pwsh, monkeypatch):
    monkeypatch.setenv("FAKE_PWSH_MODE", "error")
    env = backend.run_ps("services.ps1", {}, 30)
    assert env == {"status": "backend_error", "message": "boom"}


def test_c07_timeout(fake_pwsh, monkeypatch):
    monkeypatch.setenv("FAKE_PWSH_MODE", "sleep")
    env = backend.run_ps("services.ps1", {}, 2)
    assert env["status"] == "timeout"
    assert "2 seconds" in env["message"]


def test_c07_missing_pwsh(tmp_path, monkeypatch):
    monkeypatch.setattr(backend, "IS_WINDOWS", True)
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_PWSH", str(tmp_path / "nope" / "pwsh.exe"))
    assert backend.run_ps("services.ps1", {}, 30)["status"] == "backend_missing"


@pytest.mark.anyio
async def test_c08_unsupported_os_never_starts_pwsh(fake_pwsh, monkeypatch, tmp_path):
    _, logfile = fake_pwsh
    monkeypatch.setattr(backend, "IS_WINDOWS", False)
    disk_report = tmp_path / "dr"
    (disk_report / "src").mkdir(parents=True)
    (disk_report / "src" / "Toolkit.psm1").write_text("# stub", encoding="utf-8")
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_DISK_REPORT", str(disk_report))
    calls = {
        "disk_usage": {"path": str(tmp_path)},
        "list_services": {},
        "query_event_log": {},
        "list_startup_items": {},
        "list_installed_updates": {},
    }
    async with Client(build_server(READ_ONLY)) as c:
        for tool, args in calls.items():
            r = await c.call_tool(tool, args)
            assert not r.is_error, tool
            assert r.structured_content["status"] == "unsupported_os", tool
    assert not logfile.exists()
