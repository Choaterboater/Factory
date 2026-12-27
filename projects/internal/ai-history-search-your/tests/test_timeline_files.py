import json

from conftest import S1, S2, S3, S4


def test_timeline_all_sessions(indexed):
    tl = indexed("timeline", "--json").json()
    assert [s["session_id"] for s in tl] == [S1, S2, S3, S4]
    s1, s2, s3, s4 = tl
    assert s1 == {"session_id": S1, "cwd": "D:\\work\\alpha", "start": "2026-12-01T10:00:00.000Z",
                  "end": "2026-12-01T11:00:03.000Z", "title": "Alpha refactor", "git_branch": "main",
                  "prompts": 2, "subagent_messages": 2}
    assert (s2["title"], s2["git_branch"], s2["prompts"], s2["subagent_messages"]) == (
        "Beta haiku", "feat/haiku", 1, 0)
    assert s3["title"] == "Explain the walrus operator in Python and when assignment e…"
    assert len(s3["title"]) == 60 and s3["prompts"] == 1
    assert (s4["title"], s4["prompts"], s4["cwd"]) == ("Deep dive", 1, "E:\\deep")


def test_timeline_project_filter(indexed):
    def ids(*a):
        return [s["session_id"] for s in indexed("timeline", *a, "--json").json()]

    assert ids("beta") == [S2, S3]
    assert ids("ALPHA") == [S1]
    res = indexed("timeline", "nosuchproject", "--json")
    assert res.code == 0 and res.json() == []


def test_timeline_human(indexed):
    res = indexed("timeline", "beta")
    assert res.code == 0
    lines = res.out.strip().splitlines()
    assert len(lines) == 2 and "Beta haiku" in lines[0]


def test_files_by_prefix(indexed):
    res = indexed("files", "11111111", "--json").json()
    assert res["session_id"] == S1
    assert res["bash_calls"] == 1
    assert res["note"] == "Edits made through Bash are not tracked."
    assert res["files"] == [
        {"path": "D:\\work\\alpha\\parser.py", "tools": ["Edit"], "count": 2,
         "first_seen": "2026-12-01T10:00:05.000Z"},
        {"path": "D:\\work\\alpha\\new_module.py", "tools": ["Write"], "count": 1,
         "first_seen": "2026-12-01T10:00:10.000Z"},
        {"path": "D:\\work\\alpha\\helpers.py", "tools": ["Edit"], "count": 1,
         "first_seen": "2026-12-01T10:30:09.000Z"},
        {"path": "D:\\work\\alpha\\nb.ipynb", "tools": ["NotebookEdit"], "count": 1,
         "first_seen": "2026-12-01T11:00:03.000Z"},
    ]


def test_files_human(indexed):
    res = indexed("files", S1)
    assert res.code == 0
    lines = res.out.strip().splitlines()
    assert lines[0] == "D:\\work\\alpha\\parser.py"
    assert "Edits made through Bash are not tracked." in lines[-1]


def test_files_none_and_not_found(indexed):
    res = indexed("files", S2, "--json")
    assert res.code == 0
    assert (res.json()["files"], res.json()["bash_calls"]) == ([], 0)
    missing = indexed("files", "deadbeef")
    assert missing.code == 1 and "deadbeef" in missing.err


def test_files_ambiguous_prefix(run, root, db):
    a, b = "abcd0001-0000-4000-8000-000000000000", "abcd0002-0000-4000-8000-000000000000"
    lines = [
        {"type": "user", "sessionId": sid, "cwd": "/x", "timestamp": "2026-12-02T00:00:00Z",
         "message": {"content": f"hello from {sid}"}}
        for sid in (a, b)
    ]
    (root / "ambig").mkdir()
    (root / "ambig" / "two.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    assert run("index", "--root", str(root), "--db", str(db)).code == 0
    res = run("files", "abcd", "--db", str(db))
    assert res.code == 1
    assert a in res.err and b in res.err
    assert run("files", "abcd0001", "--db", str(db), "--json").json()["session_id"] == a
