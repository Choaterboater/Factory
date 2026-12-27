"""Acceptance tests, one per SPEC.md criterion (Sentinel).

Most run in-process through the shared fixtures; a subset runs the real installed
`ai-history` console script / `python -m` in a subprocess so the entry points, exit codes
and stdout purity are checked end to end.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from ai_history_search_your import indexer
from conftest import S1, S2, S3, S4

PROJECT = Path(__file__).resolve().parents[1]
FIXTURE = PROJECT / "tests" / "fixtures" / "projects"
S2_FILE = "C--proj-beta/22222222-2222-4222-8222-222222222222.jsonl"
S1_FILE = "D--work-alpha/11111111-1111-4111-8111-111111111111.jsonl"
S4_FILE = "E--deep/x/y/z/44444444-4444-4444-8444-444444444444.jsonl"

FRESH = {
    "files_seen": 4, "indexed": 4, "unchanged": 0, "missing": 0,
    "records": {"user": 7, "assistant": 6, "custom-title": 3, "ai-title": 1},
    "messages_indexed": 11,
    "other_types": {"api-request": 1, "attachment": 1, "cost-state": 1, "frobnicate-v9": 1},
    "bad_lines": 4, "db_messages": 11,
}


def _script() -> str:
    exe = Path(sys.executable).parent / ("ai-history.exe" if os.name == "nt" else "ai-history")
    assert exe.exists(), f"console script not installed next to {sys.executable}"
    return str(exe)


def sh(*argv: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_script(), *argv], capture_output=True, text=True, encoding="utf-8",
        env=env, timeout=60,
    )


def sids(hits) -> set[str]:
    return {h["session_id"] for h in hits}


def jq(indexed, *argv):
    res = indexed(*argv, "--json")
    assert res.code == 0, res.err
    return res.json()


# ---------- Project shape ----------

def test_c01_template_removed_and_pyproject():
    pkg = PROJECT / "src" / "ai_history_search_your"
    for name in ("main.py", "models.py", "store.py"):
        assert not (pkg / name).exists(), name
    assert not (PROJECT / "tests" / "test_api.py").exists()
    data = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["dependencies"] == []
    text = json.dumps(data).lower()
    assert "fastapi" not in text and "uvicorn" not in text
    assert data["project"]["scripts"]["ai-history"] == "ai_history_search_your.cli:main"


def test_c02_lint_and_compile():
    for cmd in (["-m", "ruff", "check", "."], ["-m", "compileall", "-q", "src"]):
        r = subprocess.run([sys.executable, *cmd], cwd=PROJECT, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("prefix", [[], ["-m"]])
def test_c03_help_both_entry_points(prefix):
    argv = [sys.executable, "-m", "ai_history_search_your", "--help"] if prefix else [_script(), "--help"]
    r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for cmd in ("index", "ask", "timeline", "files"):
        assert cmd in r.stdout


def test_c04_fixture_hashes_and_git_clean():
    expected = {
        S2_FILE: (1930, "0734547debdc6173b5bbf55f41415cdaff3ef9225a5d4a976b2cee5edaec59e0"),
        S1_FILE: (3878, "fe96ebd46276e18c594a7c993509e0b1f638b77310359e9ad94083af2863dcf0"),
        "D--work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-a1b2c3.jsonl":
            (976, "da2907f889c4c4bf567dc5d5f4c73539af00c7b60055086b4034f885ea7d3f5b"),
        S4_FILE: (2838, "de0b82d19639027e1f412b3038f55b65c5f60f127126150048f545043b892df6"),
    }
    files = sorted(p.relative_to(FIXTURE).as_posix() for p in FIXTURE.rglob("*") if p.is_file())
    assert files == sorted(expected)
    for rel, (size, digest) in expected.items():
        data = (FIXTURE / rel).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (size, digest), rel


# ---------- Indexer ----------

def test_c05_fresh_index_exact_report_via_console_script(root, db):
    r = sh("index", "--root", str(root), "--db", str(db), "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == FRESH


def test_c06_second_run_unchanged(run, root, db, indexed):
    rep = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert rep["indexed"] == 0 and rep["unchanged"] == 4 and rep["missing"] == 0
    assert rep["messages_indexed"] == 0 and rep["bad_lines"] == 0
    assert rep["other_types"] == {} and rep["db_messages"] == 11


def test_c07_append_one_line(run, root, db, indexed):
    line = {
        "type": "user", "sessionId": S4, "timestamp": "2026-12-20T00:00:00.000Z",
        "cwd": "E:\\deep", "isSidechain": False, "entrypoint": "cli",
        "message": {"role": "user", "content": "ocelot sighting"},
    }
    with open(root / S4_FILE, "ab") as fh:
        fh.write(json.dumps(line).encode() + b"\n")
    rep = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (rep["indexed"], rep["unchanged"], rep["db_messages"]) == (1, 3, 12)
    hits = jq(indexed, "ask", "ocelot")
    assert len(hits) == 1 and hits[0]["session_id"] == S4


def test_c08_touch_only(run, root, db, indexed):
    p = root / S1_FILE
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000_000))
    rep = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (rep["indexed"], rep["unchanged"], rep["db_messages"]) == (1, 3, 11)
    assert len(jq(indexed, "ask", "yak shaver")) == 1


def test_c09_delete_then_restore(run, root, db, indexed, tmp_path):
    keep = tmp_path / "keep.jsonl"
    shutil.copy2(root / S2_FILE, keep)
    (root / S2_FILE).unlink()
    rep = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (rep["files_seen"], rep["missing"], rep["db_messages"]) == (3, 1, 11)
    hits = jq(indexed, "ask", "walrus")
    assert [(h["session_id"], h["source_missing"]) for h in hits] == [(S3, True)]
    shutil.copy2(keep, root / S2_FILE)
    rep = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (rep["missing"], rep["indexed"]) == (0, 1)
    hits = jq(indexed, "ask", "walrus")
    assert [(h["session_id"], h["source_missing"]) for h in hits] == [(S3, False)]


def _snapshot(root: Path):
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file():
            st = p.stat()
            out[rel] = (st.st_size, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = "dir"
    return out


def test_c10_read_only_end_to_end(root, db):
    before = _snapshot(root)
    for argv in (
        ["index", "--root", str(root), "--db", str(db)],
        ["ask", "zebra", "--db", str(db)],
        ["timeline", "--db", str(db)],
        ["files", "11111111", "--db", str(db)],
        ["index", "--root", str(root), "--db", str(db), "--json"],
    ):
        r = sh(*argv)
        assert r.returncode == 0, (argv, r.stderr)
    assert _snapshot(root) == before


@pytest.mark.parametrize("inner", ["index.db", "C--proj-beta/x.db"])
def test_c11_db_inside_root_refused(root, inner):
    target = root / inner
    r = sh("index", "--root", str(root), "--db", str(target), "--json")
    assert r.returncode == 2
    assert "inside" in r.stderr
    assert r.stdout == ""
    assert not target.exists()


def test_c12_missing_db(tmp_path):
    nope = tmp_path / "nope.db"
    r = sh("ask", "zebra", "--db", str(nope))
    assert r.returncode == 1
    assert "ai-history index" in r.stderr
    assert not nope.exists()


def test_c13_fts5_check_stub():
    class Stub:
        def execute(self, sql, *a):
            if "VIRTUAL TABLE" in sql.upper():
                raise sqlite3.OperationalError("no such module: fts5")

    with pytest.raises(Exception) as ei:
        indexer.check_fts5(Stub())
    assert "SQLite FTS5 is not available" in str(ei.value)


def test_c14_synthetic_scale(run, tmp_path):
    big = tmp_path / "big"
    for i in range(200):
        d = big / f"proj{i % 10}"
        d.mkdir(parents=True, exist_ok=True)
        sid = f"{i:08d}-0000-4000-8000-000000000000"
        lines = []
        for j in range(250):
            role = "user" if j % 2 == 0 else "assistant"
            content = f"word{j} file{i} line" if role == "user" else [{"type": "text", "text": f"reply {j}"}]
            lines.append(json.dumps({
                "type": role, "sessionId": sid, "timestamp": f"2026-12-01T00:00:{j % 60:02d}.000Z",
                "cwd": f"C:\\p{i}", "isSidechain": False, "message": {"role": role, "content": content},
            }))
        (d / f"{sid}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    db = tmp_path / "bigdb" / "index.db"
    cold = run("index", "--root", str(big), "--db", str(db), "--json").json()
    assert cold["indexed"] == 200 and cold["db_messages"] == 50_000
    t0 = time.perf_counter()
    warm = run("index", "--root", str(big), "--db", str(db), "--json").json()
    elapsed = time.perf_counter() - t0
    assert warm["unchanged"] == 200 and warm["indexed"] == 0
    assert elapsed < 3, elapsed


# ---------- ask ----------

def test_c15_default_ask(indexed):
    hits = jq(indexed, "ask", "zebra")
    assert len(hits) == 2 and sids(hits) == {S1, S2}
    assert all(h["role"] == "user" and h["is_sidechain"] is False for h in hits)
    keys = {"session_id", "role", "timestamp", "cwd", "git_branch", "entrypoint",
            "is_sidechain", "source_missing", "snippet", "resume"}
    assert all(set(h) == keys for h in hits)


def test_c16_role_and_subagents(indexed):
    h = jq(indexed, "ask", "zebra", "--include-subagents")
    assert len(h) == 3 and sorted(x["session_id"] for x in h) == sorted([S1, S1, S2])
    assert len(jq(indexed, "ask", "zebra", "--role", "all")) == 3
    assert len(jq(indexed, "ask", "zebra", "--role", "all", "--include-subagents")) == 5


@pytest.mark.parametrize("word", ["quokka", "mongoose", "frobnicate"])
def test_c17_unindexed_text(indexed, word):
    res = indexed("ask", word, "--role", "all", "--include-subagents", "--json")
    assert res.code == 0 and res.json() == []


def test_c18_filters(indexed, monkeypatch):
    assert sids(jq(indexed, "ask", "zebra", "--entrypoint", "sdk-cli")) == {S2}
    assert sids(jq(indexed, "ask", "zebra", "--project", "ALPHA")) == {S1}
    assert sids(jq(indexed, "ask", "zebra", "--since", "2026-12-05")) == {S2}
    assert sids(jq(indexed, "ask", "zebra", "--exclude-session", S2)) == {S1}
    monkeypatch.setenv("AI_HISTORY_EXCLUDE_SESSION", S1)
    assert sids(jq(indexed, "ask", "zebra")) == {S2}


def test_c19_tokens_anded(indexed):
    hits = jq(indexed, "ask", "zebra parser")
    assert len(hits) == 1 and hits[0]["session_id"] == S1


def test_c20_long_prompt_snippet(indexed):
    hits = jq(indexed, "ask", "pangolin")
    assert len(hits) == 1 and hits[0]["session_id"] == S4
    assert "[pangolin]" in hits[0]["snippet"] and len(hits[0]["snippet"]) <= 300


def test_c21_resume_line(indexed, db):
    hits = jq(indexed, "ask", "zebra")
    for h in hits:
        assert h["resume"] == f'cd "{h["cwd"]}" && claude --resume {h["session_id"]}'
    want = 'cd "D:\\work\\alpha" && claude --resume 11111111-1111-4111-8111-111111111111'
    assert want in [h["resume"] for h in hits]
    r = sh("ask", "zebra", "--db", str(db))
    assert r.returncode == 0 and want in r.stdout


def test_c22_unbalanced_quote(indexed, db):
    res = indexed("ask", '"zebra', "--json")
    assert res.code == 0 and len(res.json()) == 2
    r = sh("ask", '"zebra', "--raw", "--db", str(db))
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1


# ---------- timeline ----------

def test_c23_timeline(indexed):
    tl = jq(indexed, "timeline")
    assert [s["session_id"] for s in tl] == [S1, S2, S3, S4]
    s1, s2, s3, s4 = tl
    assert s1["title"] == "Alpha refactor"
    assert s1["start"] == "2026-12-01T10:00:00.000Z" and s1["end"] == "2026-12-01T11:00:03.000Z"
    assert (s1["git_branch"], s1["prompts"], s1["subagent_messages"], s1["cwd"]) == (
        "main", 2, 2, "D:\\work\\alpha")
    assert (s2["title"], s2["git_branch"], s2["prompts"], s2["subagent_messages"]) == (
        "Beta haiku", "feat/haiku", 1, 0)
    assert s3["title"] == "Explain the walrus operator in Python and when assignment e…"
    assert len(s3["title"]) == 60 and s3["prompts"] == 1
    assert (s4["title"], s4["prompts"], s4["cwd"]) == ("Deep dive", 1, "E:\\deep")
    keys = {"session_id", "cwd", "start", "end", "title", "git_branch", "prompts", "subagent_messages"}
    assert all(set(s) == keys for s in tl)


def test_c24_timeline_filter(indexed):
    assert [s["session_id"] for s in jq(indexed, "timeline", "beta")] == [S2, S3]
    assert [s["session_id"] for s in jq(indexed, "timeline", "ALPHA")] == [S1]
    res = indexed("timeline", "nosuchproject", "--json")
    assert res.code == 0 and res.json() == []


# ---------- files ----------

def test_c25_files_prefix(indexed):
    out = jq(indexed, "files", "11111111")
    assert out["session_id"] == S1 and out["bash_calls"] == 1
    assert out["note"] == "Edits made through Bash are not tracked."
    got = [(f["path"], f["tools"], f["count"]) for f in out["files"]]
    assert got == [
        ("D:\\work\\alpha\\parser.py", ["Edit"], 2),
        ("D:\\work\\alpha\\new_module.py", ["Write"], 1),
        ("D:\\work\\alpha\\helpers.py", ["Edit"], 1),
        ("D:\\work\\alpha\\nb.ipynb", ["NotebookEdit"], 1),
    ]
    assert out["files"][0]["first_seen"] == "2026-12-01T10:00:05.000Z"
    fs = [f["first_seen"] for f in out["files"]]
    assert fs == sorted(fs)


def test_c26_files_empty_missing_ambiguous(run, root, db, indexed):
    out = jq(indexed, "files", S2)
    assert out["files"] == [] and out["bash_calls"] == 0
    assert indexed("files", "deadbeef").code == 1
    a1, a2 = "abcd0001-0000-4000-8000-000000000000", "abcd0002-0000-4000-8000-000000000000"
    extra = root / "X--amb" / "amb.jsonl"
    extra.parent.mkdir()
    extra.write_text("".join(
        json.dumps({"type": "user", "sessionId": s, "timestamp": "2026-12-09T00:00:00.000Z",
                    "cwd": "X:\\amb", "message": {"content": f"hello {s}"}}) + "\n"
        for s in (a1, a2)), encoding="utf-8")
    assert run("index", "--root", str(root), "--db", str(db), "--json").code == 0
    res = indexed("files", "abcd")
    assert res.code == 1 and a1 in res.err and a2 in res.err


# ---------- Output ----------

def test_c27_json_stdout_is_one_document_subprocess(root, db, tmp_path):
    env = dict(os.environ)
    assert sh("index", "--root", str(root), "--db", str(db), "--json").returncode == 0
    cmds = [
        ["index", "--root", str(root), "--db", str(db)],
        ["ask", "zebra"], ["ask", "zebra", "--include-subagents"], ["ask", "zebra", "--role", "all"],
        ["ask", "quokka", "--role", "all", "--include-subagents"], ["ask", "zebra parser"],
        ["ask", "pangolin"], ["ask", '"zebra'], ["ask", "zebra", "--project", "ALPHA"],
        ["ask", "zebra", "--since", "2026-12-05"], ["ask", "zebra", "--entrypoint", "sdk-cli"],
        ["timeline"], ["timeline", "beta"], ["timeline", "nosuchproject"],
        ["files", "11111111"], ["files", S2],
    ]
    for argv in cmds:
        full = argv if argv[0] == "index" else [*argv, "--db", str(db)]
        r = sh(*full, "--json", env=env)
        assert r.returncode == 0, (argv, r.stderr)
        json.loads(r.stdout)  # exactly one document
        assert r.stderr == "", (argv, r.stderr)
    # error paths: nothing on stdout
    for argv in (["files", "deadbeef", "--db", str(db)], ["ask", "x", "--db", str(tmp_path / "n.db")],
                 ["ask", '"zebra', "--raw", "--db", str(db)]):
        r = sh(*argv, "--json", env=env)
        assert r.returncode in (1, 2) and r.stdout == "", (argv, r.stdout)
