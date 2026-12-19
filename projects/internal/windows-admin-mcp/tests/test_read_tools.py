"""AC 9-19: read tools through the in-process Client, with the back end replaced by fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import Client

from conftest import load_fixture
from windows_admin_mcp.policy import READ_ONLY
from windows_admin_mcp.sanitize import clean
from windows_admin_mcp.server import build_server


@pytest.fixture
def server():
    return build_server(READ_ONLY)


async def call(server, tool, args):
    async with Client(server) as c:
        return await c.call_tool(tool, args)


@pytest.fixture
def disk_module(tmp_path, monkeypatch):
    dr = tmp_path / "disk-report"
    (dr / "src").mkdir(parents=True)
    (dr / "src" / "Toolkit.psm1").write_text("# stub", encoding="utf-8")
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_DISK_REPORT", str(dr))
    return dr


# ---------------------------------------------------------------- disk_usage (AC 9, 10)


@pytest.mark.anyio
async def test_c09_disk_usage_rejects_bad_paths(server, fake, tmp_path, monkeypatch, disk_module):
    a_file = tmp_path / "f.txt"
    a_file.write_text("x")
    for bad in ["relative/dir", "\\\\server\\share", "//server/share", str(a_file), str(tmp_path / "missing")]:
        r = await call(server, "disk_usage", {"path": bad})
        assert not r.is_error, bad
        assert r.structured_content["status"] == "invalid_argument", bad
    data, data2 = tmp_path / "Data", tmp_path / "Data2"
    (data / "sub").mkdir(parents=True)
    data2.mkdir()
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_DISK_ROOTS", str(data))
    r = await call(server, "disk_usage", {"path": str(data2)})
    assert r.structured_content["status"] == "invalid_argument"
    assert fake.calls == []

    fake.envelopes["disk_usage.ps1"] = {"status": "ok", "items": [], "total_bytes": 0, "row_count": 0}
    r = await call(server, "disk_usage", {"path": str(data / "sub")})
    assert r.structured_content["status"] == "ok"
    assert len(fake.calls) == 1
    script, params = fake.calls[0]
    assert script == "disk_usage.ps1"
    assert Path(params["path"]) == Path(str(data / "sub")).resolve()
    assert params["module"].endswith("Toolkit.psm1")


@pytest.mark.anyio
async def test_c09_disk_roots_case_insensitive_whole_components(server, fake, tmp_path, monkeypatch, disk_module):
    data = tmp_path / "Data"
    (data / "sub").mkdir(parents=True)
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_DISK_ROOTS", str(tmp_path / "nowhere") + __import__("os").pathsep + str(data))
    fake.envelopes["disk_usage.ps1"] = {"status": "ok", "items": [], "total_bytes": 0}
    assert (await call(server, "disk_usage", {"path": str(data)})).structured_content["status"] == "ok"
    assert (await call(server, "disk_usage", {"path": str(data / "sub")})).structured_content["status"] == "ok"


@pytest.mark.anyio
async def test_c09_top_bounds_are_tool_errors(server, fake, tmp_path, disk_module):
    for top in (0, 201):
        r = await call(server, "disk_usage", {"path": str(tmp_path), "top": top})
        assert r.is_error, top
    assert fake.calls == []


@pytest.mark.anyio
async def test_c10_missing_module_is_unavailable(server, fake, tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_DISK_REPORT", str(empty))
    r = await call(server, "disk_usage", {"path": str(tmp_path)})
    assert r.structured_content["status"] == "unavailable"
    assert "Toolkit.psm1" in r.structured_content["message"]
    assert fake.calls == []


# ---------------------------------------------------------------- services (AC 11, 12)


@pytest.mark.anyio
async def test_c11_service_paging_hand_checked(server, fake):
    fake.envelopes["services.ps1"] = load_fixture("services7.json")
    expected = [(["a", "b", "c"], "truncated", 3), (["d", "e", "f"], "truncated", 6), (["g"], "ok", None)]
    args = {"limit": 3}
    async with Client(server) as c:
        for names, status, next_offset in expected:
            r = await c.call_tool("list_services", args)
            sc = r.structured_content
            assert [i["name"] for i in sc["items"]] == names
            assert sc["status"] == status
            assert sc["total"] == 7
            if next_offset is None:
                assert sc["next_call"] is None
            else:
                assert sc["next_call"]["tool"] == "list_services"
                assert sc["next_call"]["arguments"]["offset"] == next_offset
                assert sc["next_call"]["arguments"]["limit"] == 3
                args = sc["next_call"]["arguments"]


@pytest.mark.anyio
async def test_c12_service_filters_and_detail(server, fake):
    fake.envelopes["services.ps1"] = load_fixture("services_mixed.json")
    async with Client(server) as c:
        r = await c.call_tool("list_services", {"state": "stopped", "start_type": "automatic"})
        assert [i["name"] for i in r.structured_content["items"]] == ["BITS", "gupdate"]
        r = await c.call_tool("list_services", {"name_contains": "PRINT"})
        items = r.structured_content["items"]
        assert [i["name"] for i in items] == ["Spooler"]
        assert set(items[0]) == {"name", "display_name", "state", "start_type"}
        r = await c.call_tool("list_services", {"name_contains": "print", "detail": "full"})
        assert set(r.structured_content["items"][0]) == {
            "name", "display_name", "state", "start_type", "account", "binary_path", "description",
        }
        assert r.structured_content["untrusted_fields"] == ["display_name", "description", "binary_path"]


# ---------------------------------------------------------------- events (AC 13-15)


@pytest.mark.anyio
async def test_c13_event_input_checks(server, fake):
    bad_calls = [
        {"log": "System; Remove-Item"},
        {"since_hours": 0},
        {"since_hours": 721},
        {"ids": list(range(21))},
        {"offset": 950, "limit": 100},
        {"provider": "x$(calc)"},
    ]
    async with Client(server) as c:
        for args in bad_calls:
            r = await c.call_tool("query_event_log", args)
            assert r.is_error, args
    assert fake.calls == []


def _events(n: int) -> dict:
    return {
        "status": "ok",
        "items": [
            {
                "time_created": f"2026-12-18T10:{59 - i:02d}:00Z",
                "id": 7000 + i,
                "level": "error",
                "provider": "Service Control Manager",
                "record_id": 1000 - i,
                "message": f"event {i}",
            }
            for i in range(n)
        ],
    }


@pytest.mark.anyio
async def test_c14_event_paging_keeps_until(server, fake):
    limit = 5
    fake.envelopes["events.ps1"] = _events(limit + 1)
    async with Client(server) as c:
        r = await c.call_tool("query_event_log", {"limit": limit})
        sc = r.structured_content
        assert sc["status"] == "truncated" and len(sc["items"]) == limit and sc["total"] is None
        until = fake.calls[0][1]["until"]
        assert until.endswith("Z")
        assert fake.calls[0][1]["max_events"] == 0 + limit + 1
        nxt = sc["next_call"]["arguments"]
        assert nxt["until"] == until and nxt["offset"] == limit

        fake.envelopes["events.ps1"] = _events(2 * limit + 1)
        r = await c.call_tool("query_event_log", nxt)
        assert fake.calls[1][1]["until"] == until
        assert fake.calls[1][1]["max_events"] == limit + limit + 1
        assert [i["id"] for i in r.structured_content["items"]] == [7005, 7006, 7007, 7008, 7009]

        fake.envelopes["events.ps1"] = _events(limit)
        r = await c.call_tool("query_event_log", {"limit": limit})
        assert r.structured_content["status"] == "ok"
        assert r.structured_content["next_call"] is None


@pytest.mark.anyio
async def test_c15_access_denied_is_a_status_not_an_error(server, fake):
    fake.envelopes["events.ps1"] = {"status": "access_denied", "message": "Access to 'Security' is denied."}
    r = await call(server, "query_event_log", {"log": "Security"})
    assert not r.is_error
    assert r.structured_content["status"] == "access_denied"
    assert r.structured_content["items"] == []


# ---------------------------------------------------------------- startup, updates (AC 16, 17)


@pytest.mark.anyio
async def test_c16_startup_items(server, fake):
    fake.envelopes["startup.ps1"] = load_fixture("startup.json")
    r = await call(server, "list_startup_items", {})
    sc = r.structured_content
    by_name = {i["name"]: i for i in sc["items"]}
    assert by_name["Zeta"]["enabled"] is False  # first byte 0x03
    assert by_name["alpha"]["enabled"] is True  # 0x02
    assert by_name["Beta"]["enabled"] is True  # 0x06
    assert by_name["Notes.lnk"]["enabled"] is True  # no value
    assert by_name["Setup"]["can_toggle"] is False  # RunOnce
    ids = [i["id"] for i in sc["items"]]
    assert ids == sorted(ids, key=str.casefold)
    assert set(sc["items"][0]) == {"id", "source", "name", "command", "enabled", "can_toggle"}
    assert sc["skipped_sources"] == ["HKLM_Run32"]
    assert sc["untrusted_fields"] == ["name", "command"]


@pytest.mark.anyio
async def test_c17_updates_failed_filter_kb_order(server, fake):
    fake.envelopes["updates.ps1"] = load_fixture("updates.json")
    async with Client(server) as c:
        r = await c.call_tool("list_installed_updates", {"result": "failed"})
        items = r.structured_content["items"]
        assert [i["result"] for i in items] == ["failed", "failed", "aborted"]
        assert [i["date"] for i in items] == sorted((i["date"] for i in items), reverse=True)
        assert [i["kb"] for i in items] == ["KB5050002", "KB5050001", None]
        assert r.structured_content["note"].startswith("One update can appear several times")

        r = await c.call_tool("list_installed_updates", {"result": "all"})
        items = r.structured_content["items"]
        assert r.structured_content["total"] == 6
        kb = {i["title"]: i["kb"] for i in items}
        assert kb["Security Intelligence Update for Microsoft Defender Antivirus - KB2267602 (Version 1.467.63.0)"] == "KB2267602"
        assert "update_id" not in items[0]

        r = await c.call_tool("list_installed_updates", {"result": "succeeded", "detail": "full"})
        items = r.structured_content["items"]
        assert {i["result"] for i in items} == {"succeeded", "succeeded_with_errors"}
        assert "update_id" in items[0] and "client_application_id" in items[0]


# ---------------------------------------------------------------- sanitising (AC 18)


def test_c18_clean_hand_checked():
    assert clean("\x1b[31mred\x1b[0m") == "red"
    assert clean("a\x00b\x07c") == "abc"
    assert clean("l1\r\nl2\tx") == "l1\nl2\tx"
    cut = clean("a" * 500, 300)
    assert cut == "a" * 299 + "…" and len(cut) == 300
    assert clean("a" * 300, 300) == "a" * 300
    assert clean("bidi‮override​") == "bidioverride"
    assert clean(None) == ""


@pytest.mark.anyio
async def test_c18_event_message_sanitised_and_cut(server, fake):
    env = _events(1)
    env["items"][0]["message"] = "\x1b[2J" + "m" * 5000
    fake.envelopes["events.ps1"] = env
    async with Client(server) as c:
        for detail, length in (("brief", 300), ("full", 4000)):
            r = await c.call_tool("query_event_log", {"detail": detail})
            msg = r.structured_content["items"][0]["message"]
            assert "\x1b" not in msg and len(msg) == length


@pytest.mark.anyio
async def test_c18_every_read_result_has_untrusted_fields(server, fake, tmp_path, disk_module):
    fake.envelopes.update(
        {
            "services.ps1": load_fixture("services7.json"),
            "startup.ps1": load_fixture("startup.json"),
            "updates.ps1": load_fixture("updates.json"),
            "events.ps1": _events(2),
            "disk_usage.ps1": {"status": "ok", "items": [], "total_bytes": 0},
        }
    )
    calls = {
        "disk_usage": {"path": str(tmp_path)},
        "list_services": {},
        "query_event_log": {},
        "list_startup_items": {},
        "list_installed_updates": {},
    }
    async with Client(server) as c:
        for tool, args in calls.items():
            r = await c.call_tool(tool, args)
            assert r.structured_content["untrusted_fields"], tool


@pytest.mark.anyio
async def test_backend_failure_statuses_pass_through(server, fake):
    for status in ("timeout", "backend_missing", "backend_error", "not_found"):
        fake.envelopes["services.ps1"] = {"status": status, "message": "x\x1b[0m"}
        r = await call(server, "list_services", {})
        assert not r.is_error
        assert r.structured_content["status"] == status
        assert r.structured_content["message"] == "x"


# ---------------------------------------------------------------- char budget (AC 19)


@pytest.mark.anyio
async def test_c19_char_budget_and_following_next_call(server, fake, monkeypatch):
    monkeypatch.setenv("WINDOWS_ADMIN_MCP_MAX_CHARS", "2000")
    names = [f"svc{i:03d}" for i in range(200)]
    fake.envelopes["services.ps1"] = {
        "status": "ok",
        "items": [
            {"name": n, "display_name": f"Display name for {n}", "state": "running", "start_type": "manual",
             "account": "LocalSystem", "binary_path": "x.exe", "description": "d" * 50}
            for n in reversed(names)
        ],
    }
    seen: list[str] = []
    pages = 0
    async with Client(server) as c:
        next_call = {"tool": "list_services", "arguments": {"limit": 200}}
        while next_call is not None:
            r = await c.call_tool(next_call["tool"], next_call["arguments"])
            sc = r.structured_content
            size = len(json.dumps(sc, separators=(",", ":"), ensure_ascii=False))
            assert size <= 2000 or len(sc["items"]) == 1
            seen += [i["name"] for i in sc["items"]]
            next_call = sc["next_call"]
            assert (sc["status"] == "truncated") == (next_call is not None)
            pages += 1
    assert seen == names
    assert pages > 1
