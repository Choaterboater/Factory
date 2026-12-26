import sys
import time

import pytest

from conftest import by_name, fake_cmd, pid_alive
from mcp_pack_check_packaging.checks import FAIL, PASS, SKIP, WARN, minimal_env
from mcp_pack_check_packaging.cli import parse_env
from mcp_pack_check_packaging.probe import probe


def test_ok_all_pass(tmp_path):
    record = tmp_path / "methods.txt"
    rows = probe(fake_cmd("ok", str(record)), timeout=10, exit_timeout=5)
    assert [r.name for r in rows] == [
        "initialize",
        "tools/list",
        "schema:echo",
        "description:echo",
        "clean-exit",
        "stdout-clean",
    ]
    assert all(r.status == PASS for r in rows), rows
    assert "server fake 1.0" in rows[0].detail
    # criterion 18: initialized notification sits between initialize and tools/list
    assert record.read_text(encoding="utf-8").splitlines() == [
        "initialize",
        "notifications/initialized",
        "tools/list",
    ]


def test_crash_at_start():
    rows = by_name(probe(fake_cmd("crash-at-start"), timeout=10, exit_timeout=5))
    init = rows["initialize"]
    assert init.status == FAIL
    assert "exit code 3" in init.detail
    assert "RuntimeError: fake server crashed at start" in init.detail
    assert rows["tools/list"].status == SKIP
    assert rows["clean-exit"].status == FAIL
    assert "exit code 3" in rows["clean-exit"].detail


def test_never_answer_times_out():
    start = time.monotonic()
    rows = by_name(probe(fake_cmd("never-answer"), timeout=1, exit_timeout=5))
    assert time.monotonic() - start < 15
    assert rows["initialize"].status == FAIL
    assert "timeout" in rows["initialize"].detail


def test_hang_on_eof_is_killed(monkeypatch):
    started = []
    import mcp_pack_check_packaging.probe as probe_mod

    real_server = probe_mod._Server

    class Spy(real_server):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            started.append(self.proc.pid)

    monkeypatch.setattr(probe_mod, "_Server", Spy)
    rows = by_name(probe(fake_cmd("hang-on-eof"), timeout=10, exit_timeout=1))
    assert rows["initialize"].status == PASS
    assert rows["clean-exit"].status == FAIL
    assert "did not exit within" in rows["clean-exit"].detail
    assert started and not pid_alive(started[0])


def test_exit_nonzero():
    rows = by_name(probe(fake_cmd("exit-nonzero"), timeout=10, exit_timeout=5))
    assert rows["clean-exit"].status == FAIL
    assert "exit code 2" in rows["clean-exit"].detail


def test_noisy_stdout():
    rows = by_name(probe(fake_cmd("noisy-stdout"), timeout=10, exit_timeout=5))
    assert rows["initialize"].status == PASS
    assert rows["stdout-clean"].status == FAIL
    assert "hello from server" in rows["stdout-clean"].detail


def test_paged():
    rows = probe(fake_cmd("paged"), timeout=10, exit_timeout=5)
    named = by_name(rows)
    assert "3 tools" in named["tools/list"].detail
    assert [r.name for r in rows if r.name.startswith("schema:")] == ["schema:a", "schema:b", "schema:c"]


@pytest.mark.parametrize(
    ("mode", "row", "needle"),
    [
        ("bad-schema", "schema:bad_tool", "objekt"),
        ("long-desc", "description:long_tool", "2000 bytes > 1024"),
        ("no-desc", "description:bare_tool", "missing"),
    ],
)
def test_tool_metadata_failures(mode, row, needle):
    rows = by_name(probe(fake_cmd(mode), timeout=10, exit_timeout=5))
    assert rows[row].status == FAIL
    assert needle in rows[row].detail
    assert rows["clean-exit"].status == PASS


def test_env_probe_minimal_env(monkeypatch):
    """Criterion 17: parent secrets don't reach the server; --env values do."""
    monkeypatch.setenv("PACKCHECK_SECRET_PROBE", "leak")
    import mcp_pack_check_packaging.probe as probe_mod

    seen = {}
    real = probe_mod.check_description

    def spy(desc):
        seen["desc"] = desc
        return real(desc)

    monkeypatch.setattr(probe_mod, "check_description", spy)
    probe(fake_cmd("env-probe"), env=minimal_env({}), timeout=10, exit_timeout=5)
    assert seen["desc"] == "absent"
    probe(fake_cmd("env-probe"), env=minimal_env(parse_env(["PACKCHECK_SECRET_PROBE=given"])), timeout=10, exit_timeout=5)
    assert seen["desc"] == "given"


def test_missing_command():
    rows = by_name(probe([str(sys.executable) + "-does-not-exist"], timeout=2, exit_timeout=1))
    assert rows["initialize"].status == FAIL
    assert rows["tools/list"].status == SKIP


def test_zero_tools_is_warn(tmp_path):
    server = tmp_path / "empty.py"
    server.write_text(
        "import json,sys\n"
        "for line in sys.stdin:\n"
        "    m=json.loads(line)\n"
        "    if 'id' not in m: continue\n"
        "    r={'protocolVersion':'2025-06-18','capabilities':{},'serverInfo':{'name':'e','version':'0'}}"
        " if m['method']=='initialize' else {'tools':[]}\n"
        "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n",
        encoding="utf-8",
    )
    rows = by_name(probe([sys.executable, str(server)], timeout=10, exit_timeout=5))
    assert rows["tools/list"].status == WARN
    assert rows["clean-exit"].status == PASS
