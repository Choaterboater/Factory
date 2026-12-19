"""AC 21-25: policy loading (fail closed), write-tool registration, check order and the audit log."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import anyio
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from mcp import Client

from windows_admin_mcp import backend
from windows_admin_mcp.policy import (
    READ_ONLY,
    Policy,
    PolicyError,
    load_policy,
    load_policy_from_env,
)
from windows_admin_mcp.server import build_server

READ_TOOLS = {"disk_usage", "list_installed_updates", "list_services", "list_startup_items", "query_event_log"}

EXAMPLE = {
    "version": 1,
    "allow": [
        {"action": "restart_service", "targets": ["Spooler", "wuauserv"]},
        {"action": "set_startup_item_enabled", "targets": ["HKCU_Run:OneDrive"]},
    ],
}


def write_policy(tmp_path: Path, data, audit: Path | None = None) -> Path:
    p = tmp_path / "policy.json"
    if isinstance(data, dict):
        data = dict(data)
        if audit is not None:
            data["audit_log"] = str(audit)
        p.write_text(json.dumps(data), encoding="utf-8")
    else:
        p.write_text(data, encoding="utf-8")
    return p


def audit_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.mark.anyio
async def test_c21_example_policy_adds_exactly_two_write_tools(tmp_path):
    policy = load_policy(write_policy(tmp_path, EXAMPLE))
    async with Client(build_server(policy)) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert set(tools) == READ_TOOLS | {"restart_service", "set_startup_item_enabled"}
    for name in ("restart_service", "set_startup_item_enabled"):
        ann = tools[name].annotations
        assert ann.destructive_hint is True and ann.read_only_hint is False
        assert tools[name].output_schema


BAD_POLICIES = {
    "missing": None,
    "invalid_json": "{nope",
    "version2": {**EXAMPLE, "version": 2},
    "unknown_action": {"version": 1, "allow": [{"action": "format_disk", "targets": ["C"]}]},
    "empty_targets": {"version": 1, "allow": [{"action": "restart_service", "targets": []}]},
    "wildcard": {"version": 1, "allow": [{"action": "restart_service", "targets": ["Spool*"]}]},
    "bad_item": {"version": 1, "allow": [{"action": "set_startup_item_enabled", "targets": ["Nowhere:x"]}]},
}


@pytest.mark.anyio
@pytest.mark.parametrize("case", list(BAD_POLICIES))
async def test_c22_policy_fails_closed(case, tmp_path, monkeypatch, caplog):
    data = BAD_POLICIES[case]
    path = tmp_path / "absent.json" if data is None else write_policy(tmp_path, data)
    with pytest.raises(PolicyError):
        load_policy(path)
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_POLICY", str(path))
    with caplog.at_level(logging.ERROR, logger="windows_admin_mcp"):
        policy = load_policy_from_env()
    assert policy == READ_ONLY
    assert "policy rejected" in caplog.text
    async with Client(build_server(policy)) as c:
        assert {t.name for t in (await c.list_tools()).tools} == READ_TOOLS


def test_policy_unset_is_read_only():
    assert load_policy_from_env() == READ_ONLY


@pytest.mark.anyio
async def test_c23_c24_check_order_and_audit(tmp_path, fake):
    audit = tmp_path / "audit.jsonl"
    policy = load_policy(write_policy(tmp_path, EXAMPLE, audit))
    fake.envelopes["service_action.ps1"] = {"status": "ok", "before": "running", "after": "running"}
    async with Client(build_server(policy)) as c:
        r = await c.call_tool("restart_service", {"name": "spooler"})
        assert r.structured_content["status"] == "dry_run"
        assert r.structured_content["before"] == "running"
        assert fake.calls == [
            ("service_action.ps1", {"action": "restart_service", "target": "spooler", "dry_run": True})
        ]

        r = await c.call_tool("restart_service", {"name": "BITS", "dry_run": False})
        assert r.structured_content["status"] == "denied"
        assert len(fake.calls) == 1

        r = await c.call_tool("restart_service", {"name": "a;b"})
        assert r.is_error
        assert len(fake.calls) == 1

        r = await c.call_tool("set_startup_item_enabled", {"item_id": "Bogus:x", "enabled": False})
        assert r.is_error

    lines = audit_lines(audit)
    assert len(lines) == 4  # one line per call, invalid arguments included
    for line in lines:
        assert set(line) == {"ts", "tool", "target", "dry_run", "status", "before", "after"}
        assert line["ts"].endswith("Z")
    assert [(x["tool"], x["target"], x["status"], x["dry_run"]) for x in lines] == [
        ("restart_service", "spooler", "dry_run", True),
        ("restart_service", "BITS", "denied", False),
        ("restart_service", "a;b", "invalid_argument", True),
        ("set_startup_item_enabled", "Bogus:x", "invalid_argument", True),
    ]


@pytest.mark.anyio
async def test_startup_toggle_passes_enabled(tmp_path, fake):
    audit = tmp_path / "audit.jsonl"
    policy = load_policy(write_policy(tmp_path, EXAMPLE, audit))
    fake.envelopes["startup_action.ps1"] = {"status": "ok", "before": "enabled", "after": "disabled"}
    async with Client(build_server(policy)) as c:
        r = await c.call_tool(
            "set_startup_item_enabled", {"item_id": "HKCU_Run:OneDrive", "enabled": False, "dry_run": False}
        )
        assert r.structured_content["status"] == "ok"
        assert r.structured_content["after"] == "disabled"
        r = await c.call_tool("set_startup_item_enabled", {"item_id": "HKCU_Run:onedrive", "enabled": True})
        assert r.structured_content["status"] == "denied"  # item ids compare exactly
    assert fake.calls == [
        ("startup_action.ps1",
         {"action": "set_startup_item_enabled", "target": "HKCU_Run:OneDrive", "dry_run": False, "enabled": False})
    ]
    assert [x["status"] for x in audit_lines(audit)] == ["ok", "denied"]


@pytest.mark.anyio
async def test_audit_falls_back_to_env_var(tmp_path, fake, monkeypatch):
    audit = tmp_path / "env-audit.jsonl"
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_AUDIT_LOG", str(audit))
    policy = load_policy(write_policy(tmp_path, EXAMPLE))
    fake.envelopes["service_action.ps1"] = {"status": "access_denied", "message": "denied by OS"}
    async with Client(build_server(policy)) as c:
        r = await c.call_tool("restart_service", {"name": "Spooler", "dry_run": False})
    assert r.structured_content["status"] == "access_denied"
    assert [x["status"] for x in audit_lines(audit)] == ["access_denied"]


# ---------------------------------------------------------------- AC 25: model-based property test

SERVICE_NAMES = ["Spooler", "wuauserv", "BITS", "Dhcp", "Fax", "gupdate"]
ITEM_IDS = ["HKCU_Run:OneDrive", "HKCU_Run:Steam", "Startup_User:Notes.lnk", "HKLM_Run:Agent"]
ACTIONS = ["start_service", "stop_service", "restart_service", "set_startup_item_enabled"]

policies = st.fixed_dictionaries(
    {
        "start_service": st.lists(st.sampled_from(SERVICE_NAMES), max_size=3),
        "stop_service": st.lists(st.sampled_from(SERVICE_NAMES), max_size=3),
        "restart_service": st.lists(st.sampled_from(SERVICE_NAMES), max_size=3),
        "set_startup_item_enabled": st.lists(st.sampled_from(ITEM_IDS), max_size=3),
    }
)
calls_strategy = st.lists(
    st.tuples(
        st.sampled_from(ACTIONS),
        st.integers(0, 10_000),
        st.booleans(),
        st.booleans(),
        st.booleans(),
    ),
    min_size=1,
    max_size=12,
)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(allow=policies, calls=calls_strategy)
def test_c25_backend_called_iff_allowed(allow, calls, tmp_path_factory, monkeypatch):
    tmp = tmp_path_factory.mktemp("c25")
    audit = tmp / "audit.jsonl"
    entries = [{"action": a, "targets": t} for a, t in allow.items() if t]
    policy = Policy.model_validate({"version": 1, "allow": entries, "audit_log": str(audit)})
    seen: list[tuple[str, dict]] = []

    def fake_run(script, params, timeout=None):
        seen.append((script, params))
        return {"status": "ok", "before": "x", "after": "y"}

    monkeypatch.setattr(backend, "run_ps", fake_run)
    server = build_server(policy)

    async def scenario():
        expected_backend: list[tuple[str, bool]] = []
        expected_audit: list[tuple[str, str, str]] = []
        async with Client(server) as c:
            registered = {t.name for t in (await c.list_tools()).tools}
            for action, pick, from_allowed, dry_run, enabled in calls:
                if action not in registered:
                    assert not policy.allows_action(action)
                    continue
                pool = SERVICE_NAMES if action != "set_startup_item_enabled" else ITEM_IDS
                allowed = policy.targets(action)
                target = allowed[pick % len(allowed)] if from_allowed else pool[pick % len(pool)]
                if action != "set_startup_item_enabled" and pick % 3 == 0:
                    target = target.upper()  # service names compare case-insensitively
                args = {"dry_run": dry_run}
                if action == "set_startup_item_enabled":
                    args |= {"item_id": target, "enabled": enabled}
                else:
                    args |= {"name": target}
                before = len(seen)
                r = await c.call_tool(action, args)
                is_allowed = policy.is_allowed(action, target)
                assert len(seen) - before == (1 if is_allowed else 0)
                if is_allowed:
                    assert seen[-1][1]["dry_run"] is dry_run
                    assert seen[-1][1]["target"] == target
                    expected_backend.append((target, dry_run))
                status = ("dry_run" if dry_run else "ok") if is_allowed else "denied"
                assert r.structured_content["status"] == status
                expected_audit.append((action, target, status))
        return expected_audit

    expected_audit = anyio.run(scenario)
    got = [(x["tool"], x["target"], x["status"]) for x in audit_lines(audit)]
    assert got == expected_audit
