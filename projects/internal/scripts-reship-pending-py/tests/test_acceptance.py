"""Sentinel's acceptance checks for the static criteria (1, 3, 5, 10's .gitattributes, 20) and a
few gaps the builder's tests leave open (no git call after the auth gate, no gh in dry-run)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from scripts_reship_pending_py import core, runner
from scripts_reship_pending_py.cli import main

PROJECT = Path(__file__).resolve().parent.parent


def _py_files(*dirs: str) -> list[Path]:
    return [p for d in dirs for p in (PROJECT / d).rglob("*.py")]


def test_c1_compileall_src_and_scripts():
    res = subprocess.run([sys.executable, "-m", "compileall", "-q", "src", "scripts"],
                         cwd=PROJECT, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.skipif(shutil.which("ruff") is None and
                    subprocess.run([sys.executable, "-m", "ruff", "--version"],
                                   capture_output=True).returncode != 0,
                    reason="ruff not installed")
def test_c1_ruff_clean():
    res = subprocess.run([sys.executable, "-m", "ruff", "check", "."],
                         cwd=PROJECT, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


def test_c3_no_demo_functions_left():
    pat = re.compile(r"def greet|def file_report")
    hits = [str(p) for p in _py_files("src", "tests")
            if p.name != Path(__file__).name and pat.search(p.read_text(encoding="utf-8"))]
    assert hits == []


def test_c3_console_script_help_lists_reship_only():
    exe = shutil.which("scripts-reship-pending-py",
                       path=str(Path(sys.executable).parent))
    if exe is None:
        pytest.skip("console script not installed next to this interpreter")
    res = subprocess.run([exe, "--help"], capture_output=True, text=True)
    assert res.returncode == 0
    assert "reship" in res.stdout
    assert "greet" not in res.stdout and "report" not in res.stdout


def test_c5_no_runtime_dependencies():
    data = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["dependencies"] == []


def test_c5_never_imports_factory():
    pat = re.compile(r"import factory|from factory")
    hits = [str(p) for p in _py_files("src", "scripts")
            if pat.search(p.read_text(encoding="utf-8"))]
    assert hits == []


def test_c10_gitattributes_keeps_fixture_lf():
    lines = (PROJECT / ".gitattributes").read_text(encoding="utf-8").split()
    assert "tests/fixtures/*.json" in lines and "-text" in lines


def test_c12_auth_markers_are_the_spec_constant():
    assert core.AUTH_FAILURE_MARKERS == ("HTTP 401", "Requires authentication")


def test_c20_wrapper_works_with_site_packages_disabled():
    # -S drops site-packages, so the editable install can't be what makes the import work:
    # only the wrapper's own sys.path insert of ../src can.
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    res = subprocess.run([sys.executable, "-S", "scripts/reship_pending.py", "--help"],
                         cwd=PROJECT, capture_output=True, text=True, env=env)
    assert res.returncode == 0, res.stderr
    assert "--dry-run" in res.stdout and "--timeout" in res.stdout


def test_c20_wrapper_runs_reship_subcommand(env):
    # The wrapper must prepend "reship": plain options work without naming the subcommand.
    env.branch("x")
    env.builds([(4, "x", "unshipped")])
    res = subprocess.run(
        [sys.executable, "-S", str(PROJECT / "scripts" / "reship_pending.py"),
         "--repo", str(env.repo), "--db", str(env.db), "--no-fetch", "--dry-run"],
        capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines()[-1] == "would ship 1, skipped 0, failed 0, superseded 0"
    assert env.shipped_ids() == [] and env.gh_calls() == []


def test_c6_no_git_call_after_failed_gate(env, capsys, monkeypatch):
    env.branch("x4")
    env.builds([(4, "x4", "unshipped")])
    monkeypatch.setenv("FAKE_GH_MODE", "logged_out")
    git_calls: list[tuple] = []
    real_git = runner.git
    monkeypatch.setattr(runner, "git", lambda *a: git_calls.append(a) or real_git(*a))
    # Without --no-fetch: a fetch would be the first git call if the gate didn't return.
    assert main(env.args()) == 1
    cap = capsys.readouterr()
    assert cap.out == ""
    assert cap.err.splitlines() == ["gh is not logged in: run gh auth login -h github.com"]
    assert git_calls == []
    assert env.shipped_ids() == []


def test_c6_any_nonzero_gh_code_fails_gate(env, capsys):
    # Spec: any non-zero exit from `gh auth status`, not just 1.
    from conftest import make_exe
    make_exe(env.bin, "gh", "import sys; sys.exit(4)\n")
    env.branch("x4")
    env.builds([(4, "x4", "unshipped")])
    assert main(env.args("--no-fetch")) == 1
    assert capsys.readouterr().err == "gh is not logged in: run gh auth login -h github.com\n"
    assert env.shipped_ids() == []


def test_c8_db_missing_also_in_dry_run(env, capsys):
    nope = env.tmp / "nope.db"
    assert main(["reship", "--repo", str(env.repo), "--db", str(nope), "--dry-run"]) == 2
    assert capsys.readouterr().err.startswith("error: database not found:")
    assert not nope.exists()


def test_c11_zero_ahead_table_and_json_ahead_is_int(env, capsys):
    env.branch("empty", commits=0)
    env.branch("real", commits=2)
    env.builds([(4, "empty", "unshipped"), (6, "real", "unshipped")])

    assert main(env.args("--no-fetch", "--json")) == 0
    doc = json.loads(capsys.readouterr().out)
    rows = {r["build"]: r for r in doc["rows"]}
    assert rows[4]["ahead"] == 0 and isinstance(rows[4]["ahead"], int)
    assert rows[6]["ahead"] == 2 and rows[6]["status"] == "shipped"
    assert env.shipped_ids() == ["6"]


def test_c12_401_in_stderr_only_also_stops(env, capsys):

    for b in ("x4", "x6", "x8"):
        env.branch(b)
    env.builds([(4, "x4", "unshipped"), (6, "x6", "unshipped"), (8, "x8", "unshipped")])
    env.behave({4: {"stdout": "build #4: unshipped", "stderr": "gh: Requires authentication",
                    "exit": 1}})
    assert main(env.args("--no-fetch", "--json")) == 1
    doc = json.loads(capsys.readouterr().out)
    rows = {r["build"]: r for r in doc["rows"]}
    assert env.shipped_ids() == ["4"]
    assert rows[6]["status"] == rows[8]["status"] == "not_attempted"
    assert doc["summary"] == {"shipped": 0, "skipped": 0, "failed": 1, "not_attempted": 2,
                              "superseded": 0, "would_ship": 0}
