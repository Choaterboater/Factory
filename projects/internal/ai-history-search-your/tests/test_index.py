import hashlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

import pytest

from ai_history_search_your.indexer import FTS5_MISSING, Fts5Unavailable, check_fts5
from conftest import FIXTURE_ROOT, S3, S4

FIXTURE_HASHES = {
    "C--proj-beta/22222222-2222-4222-8222-222222222222.jsonl":
        (1930, "0734547debdc6173b5bbf55f41415cdaff3ef9225a5d4a976b2cee5edaec59e0"),
    "D--work-alpha/11111111-1111-4111-8111-111111111111.jsonl":
        (3878, "fe96ebd46276e18c594a7c993509e0b1f638b77310359e9ad94083af2863dcf0"),
    "D--work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-a1b2c3.jsonl":
        (976, "da2907f889c4c4bf567dc5d5f4c73539af00c7b60055086b4034f885ea7d3f5b"),
    "E--deep/x/y/z/44444444-4444-4444-8444-444444444444.jsonl":
        (2838, "de0b82d19639027e1f412b3038f55b65c5f60f127126150048f545043b892df6"),
}
BETA = "C--proj-beta/22222222-2222-4222-8222-222222222222.jsonl"
ALPHA = "D--work-alpha/11111111-1111-4111-8111-111111111111.jsonl"
DEEP = "E--deep/x/y/z/44444444-4444-4444-8444-444444444444.jsonl"

EXPECTED_FRESH = {
    "files_seen": 4, "indexed": 4, "unchanged": 0, "missing": 0,
    "records": {"user": 7, "assistant": 6, "custom-title": 3, "ai-title": 1},
    "messages_indexed": 11,
    "other_types": {"api-request": 1, "attachment": 1, "cost-state": 1, "frobnicate-v9": 1},
    "bad_lines": 4, "db_messages": 11,
}


def test_fixture_files_unchanged():
    found = {p.relative_to(FIXTURE_ROOT).as_posix() for p in FIXTURE_ROOT.rglob("*.jsonl")}
    assert found == set(FIXTURE_HASHES)
    for rel, (size, sha) in FIXTURE_HASHES.items():
        data = (FIXTURE_ROOT / rel).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (size, sha), rel


def test_fresh_index_report(indexed):
    assert indexed.fresh.json() == EXPECTED_FRESH


def test_second_run_is_unchanged(run, root, db, indexed):
    res = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert res == {"files_seen": 4, "indexed": 0, "unchanged": 4, "missing": 0, "records": {},
                   "messages_indexed": 0, "other_types": {}, "bad_lines": 0, "db_messages": 11}


def test_append_reindexes_only_that_file(run, root, db, indexed):
    rec = {"type": "user", "isSidechain": False, "sessionId": S4, "cwd": "E:\\deep",
           "timestamp": "2026-12-21T08:00:00.000Z", "message": {"role": "user", "content": "ocelot sighting"}}
    with open(root / DEEP, "ab") as fh:
        fh.write(json.dumps(rec).encode() + b"\n")
    res = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (res["indexed"], res["unchanged"], res["db_messages"]) == (1, 3, 12)
    hits = indexed("ask", "ocelot", "--json").json()
    assert [h["session_id"] for h in hits] == [S4]


def test_touch_only_reparses_without_duplicates(run, root, db, indexed):
    st = os.stat(root / ALPHA)
    os.utime(root / ALPHA, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000_000))
    res = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (res["indexed"], res["unchanged"], res["db_messages"]) == (1, 3, 11)
    assert len(indexed("ask", "yak shaver", "--json").json()) == 1


def test_deleted_file_rows_kept_and_restored(run, root, db, indexed, tmp_path):
    saved = tmp_path / "saved.jsonl"
    shutil.copy2(root / BETA, saved)
    (root / BETA).unlink()
    res = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (res["files_seen"], res["missing"], res["db_messages"]) == (3, 1, 11)
    hits = indexed("ask", "walrus", "--json").json()
    assert [(h["session_id"], h["source_missing"]) for h in hits] == [(S3, True)]

    shutil.copy2(saved, root / BETA)
    res = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert (res["missing"], res["indexed"], res["db_messages"]) == (0, 1, 11)
    hits = indexed("ask", "walrus", "--json").json()
    assert [(h["session_id"], h["source_missing"]) for h in hits] == [(S3, False)]


def snapshot(root: Path) -> dict:
    snap = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_file():
            st = p.stat()
            snap[rel] = (st.st_size, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = "dir"
    return snap


def test_commands_never_write_to_root(run, root, db):
    before = snapshot(root)
    assert run("index", "--root", str(root), "--db", str(db)).code == 0
    assert run("ask", "zebra", "--db", str(db)).code == 0
    assert run("timeline", "--db", str(db)).code == 0
    assert run("files", "11111111", "--db", str(db)).code == 0
    assert snapshot(root) == before


@pytest.mark.parametrize("inner", ["index.db", "C--proj-beta/x.db"])
def test_db_inside_root_is_refused(run, root, inner):
    target = root / inner
    res = run("index", "--root", str(root), "--db", str(target), "--json")
    assert res.code == 2
    assert "inside" in res.err
    assert res.out == ""
    assert not target.exists()


def test_db_inside_root_via_env_is_refused(run, root, monkeypatch):
    monkeypatch.setenv("AI_HISTORY_ROOT", str(root))
    monkeypatch.setenv("AI_HISTORY_DB", str(root / "x.db"))
    res = run("index")
    assert res.code == 2 and "inside" in res.err
    assert not (root / "x.db").exists()


def test_env_vars_select_root_and_db(run, root, db, monkeypatch):
    monkeypatch.setenv("AI_HISTORY_ROOT", str(root))
    monkeypatch.setenv("AI_HISTORY_DB", str(db))
    assert run("index", "--json").json()["db_messages"] == 11
    assert len(run("ask", "zebra", "--json").json()) == 2


def test_missing_root_is_usage_error(run, tmp_path, db):
    res = run("index", "--root", str(tmp_path / "nope"), "--db", str(db))
    assert res.code == 2 and "not found" in res.err
    assert not db.exists()


@pytest.mark.parametrize("argv", [["ask", "zebra"], ["timeline"], ["files", "1111"]])
def test_query_without_db_exits_1_and_creates_nothing(run, tmp_path, argv):
    nope = tmp_path / "nope.db"
    res = run(*argv, "--db", str(nope))
    assert res.code == 1
    assert "ai-history index" in res.err
    assert not nope.exists()


class _NoFts5Conn:
    def execute(self, sql, *args):
        if "fts5" in sql.lower():
            raise sqlite3.OperationalError("no such module: fts5")
        raise AssertionError("unexpected SQL")


def test_fts5_check_reports_missing_module():
    with pytest.raises(Fts5Unavailable) as exc:
        check_fts5(_NoFts5Conn())
    assert FTS5_MISSING in str(exc.value)


def test_fts5_missing_exits_1(run, root, db, monkeypatch):
    from ai_history_search_your import indexer

    def boom(conn):
        raise Fts5Unavailable(FTS5_MISSING)

    monkeypatch.setattr(indexer, "check_fts5", boom)
    res = run("index", "--root", str(root), "--db", str(db))
    assert res.code == 1 and FTS5_MISSING in res.err


def test_synthetic_scale_warm_run_is_fast(run, tmp_path):
    root = tmp_path / "big"
    for i in range(200):
        d = root / f"proj-{i % 10}"
        d.mkdir(parents=True, exist_ok=True)
        sid = f"{i:08d}-0000-4000-8000-000000000000"
        lines = []
        for j in range(250):
            role = "user" if j % 2 == 0 else "assistant"
            content = (f"prompt {j} about topic{i}" if role == "user"
                       else [{"type": "text", "text": f"reply {j} for topic{i}"}])
            lines.append(json.dumps({"type": role, "sessionId": sid, "cwd": f"/p/{i % 10}",
                                     "timestamp": f"2026-01-01T00:{j // 60:02d}:{j % 60:02d}.000Z",
                                     "message": {"role": role, "content": content}}))
        (d / f"{sid}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    db = tmp_path / "big.db"
    cold = run("index", "--root", str(root), "--db", str(db), "--json").json()
    assert cold["indexed"] == 200 and cold["db_messages"] == 50_000
    t0 = time.perf_counter()
    warm = run("index", "--root", str(root), "--db", str(db), "--json").json()
    elapsed = time.perf_counter() - t0
    assert warm["unchanged"] == 200 and warm["indexed"] == 0
    assert elapsed < 3.0
