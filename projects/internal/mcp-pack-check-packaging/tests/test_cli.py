import json
import subprocess
import sys
from pathlib import Path

import pytest

import mcp_pack_check_packaging.cli as cli
from conftest import ROW_RE, run_cli
from mcp_pack_check_packaging import install
from mcp_pack_check_packaging.checks import FAIL, PASS, Row


def _no_scripts(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "noscripts"\nversion = "0"\n', encoding="utf-8")
    return tmp_path


def _one_script(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "one"\nversion = "0"\n[project.scripts]\none = "one.server:main"\n', encoding="utf-8"
    )
    return tmp_path


def _assert_help(proc):
    assert proc.returncode == 0, proc.stderr
    for flag in ("--script", "--env", "--json", "--keep-venv"):
        assert flag in proc.stdout


def test_help_module():
    _assert_help(run_cli("--help", timeout=60))


@pytest.mark.parametrize("script", ["mcp-pack-check", "mcp-pack-check-packaging"])
def test_help_console_scripts(script):
    exe = Path(sys.executable).parent / (script + (".exe" if sys.platform == "win32" else ""))
    if not exe.is_file():
        pytest.fail(f"{exe} missing: install the project with pip install -e .[dev]")
    _assert_help(subprocess.run([str(exe), "--help"], capture_output=True, text=True, timeout=60))


def test_missing_dir_exits_2():
    proc = run_cli("does-not-exist", timeout=60)
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "not a directory" in proc.stderr


def test_no_pyproject_exits_2(tmp_path, capsys):
    assert cli.main([str(tmp_path)]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "pyproject.toml" in out.err


def test_bad_toml_exits_2(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text("[project\n", encoding="utf-8")
    assert cli.main([str(tmp_path)]) == 2
    assert capsys.readouterr().out == ""


def test_env_without_equals_exits_2(tmp_path, capsys):
    assert cli.main([str(_one_script(tmp_path)), "--env", "NOEQUALS"]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "KEY=VALUE" in out.err


def test_no_scripts_fails_without_venv(tmp_path, capsys, monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("make_venv must not be called")

    monkeypatch.setattr(install, "make_venv", boom)
    assert cli.main([str(_no_scripts(tmp_path))]) == 1
    lines = capsys.readouterr().out.splitlines()
    rows = [ROW_RE.match(ln).groups() for ln in lines if ROW_RE.match(ln)]
    assert rows[0][:2] == ("FAIL", "entry-point")
    assert [r[0] for r in rows[1:]] == ["SKIP"] * 6
    assert lines[-1].startswith("RESULT: FAIL (0 passed, 1 failed, 0 warned, 6 skipped)")


def test_json_output(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(install, "make_venv", lambda *_a: (_ for _ in ()).throw(AssertionError()))
    assert cli.main([str(_no_scripts(tmp_path)), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"project", "script", "ok", "checks"}
    assert data["ok"] is False and data["script"] is None
    assert data["checks"][0]["name"] == "entry-point"
    assert data["checks"][0]["status"] == "FAIL"
    assert isinstance(data["checks"][0]["detail"], str)
    assert set(data["checks"][0]) == {"name", "status", "detail"}


def test_install_failure_cleans_up(tmp_path, capsys, monkeypatch):
    proj = _one_script(tmp_path / "proj")
    tmp_root = tmp_path / "tmp"
    tmp_root.mkdir()
    monkeypatch.setattr(cli.tempfile, "tempdir", str(tmp_root))
    monkeypatch.setattr(install, "make_venv", lambda d: d / "python")
    monkeypatch.setattr(install, "pip_install", lambda *_a: install.PipResult(1, "Collecting one\nERROR: boom\n"))
    assert cli.main([str(proj)]) == 1
    out = capsys.readouterr().out
    assert "boom" in out
    rows = [ROW_RE.match(ln).groups() for ln in out.splitlines() if ROW_RE.match(ln)]
    assert rows[1][:2] == ("FAIL", "install")
    assert all(r[0] == "SKIP" for r in rows[2:])
    assert list(tmp_root.iterdir()) == []


def test_script_not_in_venv(tmp_path, capsys, monkeypatch):
    proj = _one_script(tmp_path / "proj")
    monkeypatch.setattr(install, "make_venv", lambda d: d / "python")
    monkeypatch.setattr(install, "pip_install", lambda *_a: install.PipResult(0, ""))
    assert cli.main([str(proj)]) == 1
    out = capsys.readouterr().out
    assert "FAIL  script-found" in out
    assert "not looked up on PATH" in out


def test_render_table_indents_extra_lines():
    text = cli.render_table([Row("initialize", FAIL, "boom\nline two"), Row("x", PASS, "ok")])
    lines = text.splitlines()
    assert lines[0] == "FAIL  initialize  boom"
    assert lines[1] == "      line two" and not ROW_RE.match(lines[1])
    assert lines[2] == "PASS  x           ok"
    assert lines[-1] == "RESULT: FAIL (1 passed, 1 failed, 0 warned, 0 skipped)"
