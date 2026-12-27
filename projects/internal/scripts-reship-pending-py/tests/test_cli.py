import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts_reship_pending_py.cli import main

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIXTURE = HERE / "fixtures" / "builds_2026-12-27.json"
FIXTURE_SHA256 = "bceccb50f0699281e3ecc4b0a094335b6af3aabe4c168ac15268a63dd99fd5fe"
AUTH_401 = ("build #6: unshipped pr create failed: HTTP 401: Requires authentication "
            "(https://api.github.com/graphql)")
EXISTS = 'build #6: unshipped pr create failed: a pull request for branch "x" already exists'


def run_json(capsys, argv):
    code = main(argv)
    cap = capsys.readouterr()
    return code, json.loads(cap.out), cap.err


def by_id(doc):
    return {r["build"]: r for r in doc["rows"]}


def three_builds(env):
    for b in ("x4", "x6", "x8"):
        env.branch(b)
    env.builds([(4, "x4", "unshipped"), (6, "x6", "unshipped"), (8, "x8", "unshipped")])


def test_help_lists_reship_only(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "reship" in out and "greet" not in out and "report" not in out


def test_reship_help_lists_options(capsys):
    with pytest.raises(SystemExit):
        main(["reship", "--help"])
    out = capsys.readouterr().out
    for opt in ("--repo", "--db", "--base", "--no-fetch", "--dry-run", "--json", "--timeout"):
        assert opt in out


def test_requires_command():
    with pytest.raises(SystemExit):
        main([])


def test_auth_gate_logged_out(env, capsys, monkeypatch):
    env.branch("x4")
    env.builds([(4, "x4", "unshipped")])
    monkeypatch.setenv("FAKE_GH_MODE", "logged_out")
    assert main(env.args("--no-fetch")) == 1
    cap = capsys.readouterr()
    assert cap.out == ""
    assert cap.err == "gh is not logged in: run gh auth login -h github.com\n"
    assert env.gh_calls() == ["auth status"]
    assert env.shipped_ids() == []


def test_gh_missing(env, capsys, monkeypatch, tmp_path):
    env.branch("x4")
    env.builds([(4, "x4", "unshipped")])
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert main(env.args("--no-fetch")) == 1
    cap = capsys.readouterr()
    assert cap.err == ("gh not found on PATH: install GitHub CLI and run "
                       "gh auth login -h github.com\n")
    assert env.shipped_ids() == []


def test_db_missing(env, capsys):
    nope = env.tmp / "nope.db"
    assert main(["reship", "--repo", str(env.repo), "--db", str(nope), "--no-fetch"]) == 2
    assert capsys.readouterr().err.startswith("error: database not found:")
    assert not nope.exists()


def test_newest_per_branch(env, capsys):
    env.branch("x")
    env.builds([(2, "x", "pass", "https://github.com/o/r/pull/2"),
                (3, "x", "unshipped"), (5, "x", "unshipped"), (9, "x", "unshipped")])
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 0
    assert env.shipped_ids() == ["9"]
    rows = by_id(doc)
    assert sorted(rows) == [3, 5, 9]
    for i in (3, 5):
        assert rows[i]["status"] == "superseded"
        assert rows[i]["detail"] == "superseded by #9"
        assert rows[i]["ahead"] is None
    assert rows[9]["status"] == "shipped"
    assert rows[9]["pr_url"] == "https://github.com/o/r/pull/9"


def test_snapshot_plan_dry_run(env, capsys):
    raw = FIXTURE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == FIXTURE_SHA256
    data = json.loads(raw)
    for branch in sorted({d["branch"] for d in data if d["status"] == "unshipped"}):
        env.branch(branch)
    env.builds([(d["id"], d["branch"], d["status"],
                 f"https://github.com/o/r/pull/{d['id']}" if d["has_pr"] else None)
                for d in data])
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--dry-run", "--json"))
    assert code == 0
    assert doc["dry_run"] is True
    would = [r["build"] for r in doc["rows"] if r["status"] == "would_ship"]
    sup = [r["build"] for r in doc["rows"] if r["status"] == "superseded"]
    assert would == [8, 9, 10, 11, 12, 13, 15, 16, 18, 19, 20, 21, 22, 23, 24, 25,
                     27, 28, 29, 30, 31, 32]
    assert sup == [14, 17, 26]
    assert len(doc["rows"]) == 25
    assert doc["summary"]["would_ship"] == 22 and doc["summary"]["superseded"] == 3
    assert env.gh_calls() == [] and env.shipped_ids() == []


def test_zero_ahead_skipped(env, capsys):
    env.branch("empty", commits=0)
    env.builds([(4, "empty", "unshipped")])
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 0
    row = by_id(doc)[4]
    assert (row["status"], row["detail"], row["ahead"]) == ("skipped", "0 ahead of main", 0)
    assert env.shipped_ids() == []


def test_stop_at_first_401(env, capsys):
    three_builds(env)
    env.behave({6: {"stdout": AUTH_401, "exit": 1}})
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 1
    assert env.shipped_ids() == ["4", "6"]
    rows = by_id(doc)
    assert rows[4]["status"] == "shipped"
    assert rows[6]["status"] == "failed" and rows[6]["detail"] == AUTH_401
    assert rows[8]["status"] == "not_attempted"
    assert rows[8]["detail"] == "not attempted (stopped at 401)"
    assert rows[8]["ahead"] is None
    assert doc["summary"]["not_attempted"] == 1


def test_other_failure_continues(env, capsys):
    three_builds(env)
    env.behave({6: {"stdout": EXISTS, "exit": 1}})
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 1
    assert env.shipped_ids() == ["4", "6", "8"]
    rows = by_id(doc)
    assert rows[6]["status"] == "failed" and rows[6]["detail"] == EXISTS
    for i in (4, 8):
        assert rows[i]["status"] == "shipped"
        assert rows[i]["pr_url"] == f"https://github.com/o/r/pull/{i}"


def test_build_id_401_is_not_auth_failure(env, capsys):
    env.branch("a")
    env.branch("b")
    env.builds([(401, "a", "unshipped"), (402, "b", "unshipped")])
    env.behave({401: {"stdout": 'build #401: unshipped pr create failed: a pull request '
                                'for branch "a" already exists', "exit": 1}})
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 1
    assert env.shipped_ids() == ["401", "402"]
    assert by_id(doc)[402]["status"] == "shipped"


def test_child_gets_temp_db_and_db_unchanged(env, capsys):
    three_builds(env)
    before = hashlib.sha256(env.db.read_bytes()).hexdigest()
    run_json(capsys, env.args("--no-fetch", "--json"))
    lines = [ln for ln in env.factory_log.read_text().splitlines() if ln]
    assert len(lines) == 3
    assert all(ln.endswith(" " + str(env.db.resolve())) for ln in lines)
    assert hashlib.sha256(env.db.read_bytes()).hexdigest() == before


def test_table_output(env, capsys):
    env.branch("ship")
    env.branch("same", commits=0)
    env.builds([(3, "ship", "unshipped"), (5, "ship", "unshipped"), (7, "same", "unshipped")])
    assert main(env.args("--no-fetch")) == 0
    lines = capsys.readouterr().out.splitlines()
    header = lines[0]
    for word in ("build", "branch", "ahead", "result"):
        assert word in header
    rows = lines[1:-1]
    assert len(rows) == 3 and all(r.startswith("#") for r in rows)
    assert "https://github.com/o/r/pull/5" in next(r for r in rows if r.startswith("#5"))
    assert lines[-1] == "shipped 1, skipped 1, failed 0, not attempted 0, superseded 1"


def test_base_fallback_and_fetch_warning(env, capsys):
    env.branch("x")
    env.builds([(4, "x", "unshipped")])
    code, doc, err = run_json(capsys, env.args("--json"))
    assert code == 0
    assert any(ln.startswith("warning: git fetch origin failed") for ln in err.splitlines())
    assert "base origin/main not found, using main" in err.splitlines()
    assert doc["base"] == "main"
    assert by_id(doc)[4]["status"] == "shipped"


def test_branch_not_found_continues(env, capsys):
    env.branch("real")
    env.builds([(4, "ghost", "unshipped"), (6, "real", "unshipped")])
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json"))
    assert code == 1
    rows = by_id(doc)
    assert rows[4]["status"] == "failed" and rows[4]["detail"] == "branch not found"
    assert rows[4]["ahead"] is None
    assert rows[6]["status"] == "shipped"
    assert env.shipped_ids() == ["6"]


def test_timeout_continues(env, capsys):
    env.branch("slow")
    env.branch("fast")
    env.builds([(4, "slow", "unshipped"), (6, "fast", "unshipped")])
    env.behave({4: {"sleep": 5}})
    code, doc, _ = run_json(capsys, env.args("--no-fetch", "--json", "--timeout", "1"))
    assert code == 1
    rows = by_id(doc)
    assert rows[4]["status"] == "failed" and rows[4]["detail"] == "timeout after 1s"
    assert rows[6]["status"] == "shipped"


def test_env_defaults_for_repo_and_db(env, capsys, monkeypatch):
    env.branch("x")
    env.builds([(4, "x", "unshipped")])
    monkeypatch.setenv("FACTORY_HOME", str(env.repo))
    monkeypatch.setenv("FACTORY_DB", str(env.db))
    code, doc, _ = run_json(capsys, ["reship", "--no-fetch", "--dry-run", "--json"])
    assert code == 0 and by_id(doc)[4]["status"] == "would_ship"


def test_wrapper_runs_without_install():
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    res = subprocess.run([sys.executable, "scripts/reship_pending.py", "--help"],
                         cwd=PROJECT, capture_output=True, text=True, env=env)
    assert res.returncode == 0, res.stderr
    assert "--dry-run" in res.stdout
