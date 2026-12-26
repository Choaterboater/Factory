"""Sentinel's acceptance tests: SPEC criteria not already pinned by the builder's tests,
driven through the real CLI entry (main / subprocess) where possible."""

import json
import sys
import tomllib

import pytest

import mcp_pack_check_packaging.cli as cli
from conftest import FAKE, FIXTURES, PROJECT_ROOT, ROW_RE, run_cli
from mcp_pack_check_packaging import install
from mcp_pack_check_packaging.probe import probe as real_probe


# -- criterion 3: scaffold cleanup and pyproject ---------------------------------------------
def test_c3_template_removed_and_pyproject():
    assert not (PROJECT_ROOT / "src" / "mcp_pack_check_packaging" / "server.py").exists()
    assert not (PROJECT_ROOT / "tests" / "test_server.py").exists()
    data = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    assert "jsonschema>=4.18" in [d.replace(" ", "") for d in deps]
    assert not any(d.strip().lower().split(">")[0].split("=")[0].split("[")[0].strip() == "mcp" for d in deps)
    scripts = data["project"]["scripts"]
    assert scripts["mcp-pack-check"] == "mcp_pack_check_packaging.cli:main"
    assert scripts["mcp-pack-check-packaging"] == "mcp_pack_check_packaging.cli:main"
    assert any(m.startswith("slow") for m in data["tool"]["pytest"]["ini_options"]["markers"])


# -- criterion 17 through the CLI orchestration (not just minimal_env directly) --------------
def _cli_env_probe(tmp_path, monkeypatch, extra_args):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "envp"\nversion = "0"\n[project.scripts]\nenvp = "envp:main"\n', encoding="utf-8"
    )
    monkeypatch.setenv("PACKCHECK_SECRET_PROBE", "leak")
    monkeypatch.setattr(install, "make_venv", lambda d: d / "python")
    monkeypatch.setattr(install, "pip_install", lambda *_a: install.PipResult(0, ""))
    exe = tmp_path / "fake.exe"
    exe.write_text("x", encoding="utf-8")
    monkeypatch.setattr(install, "script_path", lambda *_a: exe)
    seen = {}

    def spy_probe(cmd, env, **kw):
        seen["cmd"] = cmd
        seen["env"] = env
        # run the fake env-probe server with the exact env the CLI built
        return real_probe([sys.executable, str(FAKE), "env-probe"], env=env, **kw)

    monkeypatch.setattr(cli, "probe", spy_probe)
    assert cli.main([str(proj), "--json", *extra_args]) == 0
    return seen


def test_c17_cli_does_not_leak_parent_env(tmp_path, monkeypatch, capsys):
    seen = _cli_env_probe(tmp_path, monkeypatch, [])
    assert seen["cmd"] == [str(tmp_path / "fake.exe")]
    assert "PACKCHECK_SECRET_PROBE" not in seen["env"]
    assert seen["env"]["PYTHONIOENCODING"] == "utf-8"
    data = json.loads(capsys.readouterr().out)
    desc = [c for c in data["checks"] if c["name"] == "description:env_tool"]
    assert desc and desc[0]["detail"] == "6 bytes"  # "absent"


def test_c17_cli_env_flag_reaches_server(tmp_path, monkeypatch, capsys):
    seen = _cli_env_probe(tmp_path, monkeypatch, ["--env", "PACKCHECK_SECRET_PROBE=given"])
    assert seen["env"]["PACKCHECK_SECRET_PROBE"] == "given"
    data = json.loads(capsys.readouterr().out)
    desc = [c for c in data["checks"] if c["name"] == "description:env_tool"]
    assert desc[0]["detail"] == "5 bytes"  # "given"


# -- dependency rule: rows 8 and 9 still run when tools/list fails -------------------------
def test_tools_list_error_still_runs_exit_and_stdout_rows(tmp_path):
    server = tmp_path / "tl_err.py"
    server.write_text(
        "import json,sys\n"
        "for line in sys.stdin:\n"
        "    m=json.loads(line)\n"
        "    if 'id' not in m: continue\n"
        "    if m['method']=='initialize':\n"
        "        out={'result':{'protocolVersion':'2025-06-18','capabilities':{},'serverInfo':{'name':'e','version':'0'}}}\n"
        "    else:\n"
        "        out={'error':{'code':-32603,'message':'kaput'}}\n"
        "    out.update(jsonrpc='2.0', id=m['id'])\n"
        "    print(json.dumps(out),flush=True)\n",
        encoding="utf-8",
    )
    rows = real_probe([sys.executable, str(server)], timeout=10, exit_timeout=5)
    names = [r.name for r in rows]
    assert names == ["initialize", "tools/list", "clean-exit", "stdout-clean"]
    st = {r.name: r for r in rows}
    assert st["tools/list"].status == "FAIL" and "kaput" in st["tools/list"].detail
    assert st["clean-exit"].status == "PASS"
    assert st["stdout-clean"].status == "PASS"


# -- criterion 22 via the real subprocess (stdout empty for every usage error) ---------------
@pytest.mark.parametrize("case", ["no-pyproject", "noequals", "bad-toml"])
def test_c22_usage_errors_subprocess(tmp_path, case):
    args = [str(tmp_path)]
    if case == "noequals":
        (tmp_path / "pyproject.toml").write_text('[project]\nname="x"\n', encoding="utf-8")
        args += ["--env", "NOEQUALS"]
    elif case == "bad-toml":
        (tmp_path / "pyproject.toml").write_text("[project\n", encoding="utf-8")
    proc = run_cli(*args, timeout=60)
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert proc.stderr.strip() and len(proc.stderr.strip().splitlines()) == 1


# -- criterion 6 (extra): stderr-tail lines never parse as rows ----------------------------
@pytest.mark.slow
def test_c6_broken_entry_row_set_is_exact():
    proc = run_cli(str(FIXTURES / "broken_entry"))
    assert proc.returncode == 1
    lines = proc.stdout.splitlines()
    rows = [ROW_RE.match(ln).group(2) for ln in lines if ROW_RE.match(ln)]
    assert rows == ["entry-point", "install", "script-found", "initialize", "tools/list", "clean-exit", "stdout-clean"]
    assert any("cannot import name 'mian'" in ln and ln.startswith("      ") for ln in lines)
    assert lines[-1].startswith("RESULT: FAIL (4 passed, 2 failed, 0 warned, 1 skipped)")


# -- criterion 26: README content -----------------------------------------------------------
def test_c26_readme():
    text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    for row in ("entry-point", "install", "script-found", "initialize", "tools/list", "schema:",
                "description:", "clean-exit", "stdout-clean"):
        assert f"`{row}" in text, row
    for flag in ("--script", "--env", "--json", "--timeout", "--exit-timeout", "--install-timeout",
                 "--protocol-version", "--keep-venv"):
        assert flag in text, flag
    assert "Exit codes" in text or "exit codes" in text
    assert "runs the target project's code" in text
    assert "PYTHONIOENCODING=utf-8" in text and "USERPROFILE" in text
    assert "projects/internal/mcp-pack-check/" in text  # folder-name mismatch
    assert "davynaut/mcp-compat" in text and "MIT" in text and "no code was copied" in text
    assert ("python -m pip install ./projects/internal/mcp-pack-check-packaging && "
            "mcp-pack-check projects/internal/<proj>") in text


# -- row 3 / AGENTS rule 4: never fall back to PATH -----------------------------------------
def test_script_found_never_uses_path(tmp_path, monkeypatch, capsys):
    """The chosen script name exists on PATH (python), but not in the venv -> FAIL."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "p"\nversion = "0"\n[project.scripts]\npython = "p:main"\n', encoding="utf-8"
    )
    import shutil

    assert shutil.which("python"), "test needs python on PATH"
    monkeypatch.setattr(install, "make_venv", lambda d: d / "python")
    monkeypatch.setattr(install, "pip_install", lambda *_a: install.PipResult(0, ""))
    assert cli.main([str(proj)]) == 1
    out = capsys.readouterr().out
    assert "FAIL  script-found" in out
    assert "SKIP  initialize" in out


# -- row 8: exit 0 with a Traceback on stderr is still a FAIL ------------------------------
def test_clean_exit_traceback_in_stderr_fails(tmp_path):
    server = tmp_path / "tb.py"
    server.write_text(
        "import json,sys\n"
        "for line in sys.stdin:\n"
        "    m=json.loads(line)\n"
        "    if 'id' not in m: continue\n"
        "    r={'protocolVersion':'2025-06-18','capabilities':{},'serverInfo':{'name':'t','version':'0'}}"
        " if m['method']=='initialize' else {'tools':[]}\n"
        "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n"
        "sys.stderr.write('Traceback (most recent call last):\\n  boom\\nValueError: x\\n')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    rows = {r.name: r for r in real_probe([sys.executable, str(server)], timeout=10, exit_timeout=5)}
    assert rows["clean-exit"].status == "FAIL"
    assert "Traceback in stderr" in rows["clean-exit"].detail
