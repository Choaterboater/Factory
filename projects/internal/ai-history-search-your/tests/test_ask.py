from conftest import S1, S2, S4


def sessions(hits):
    return {h["session_id"] for h in hits}


def test_default_searches_human_prompts_only(indexed):
    hits = indexed("ask", "zebra", "--json").json()
    assert len(hits) == 2
    assert sessions(hits) == {S1, S2}
    assert all(h["role"] == "user" and h["is_sidechain"] is False for h in hits)
    assert set(hits[0]) == {"session_id", "role", "timestamp", "cwd", "git_branch", "entrypoint",
                            "is_sidechain", "source_missing", "snippet", "resume"}


def test_role_and_subagent_switches(indexed):
    sub = indexed("ask", "zebra", "--include-subagents", "--json").json()
    assert len(sub) == 3
    assert sorted(h["session_id"] for h in sub) == sorted([S1, S1, S2])
    assert len(indexed("ask", "zebra", "--role", "all", "--json").json()) == 3
    assert len(indexed("ask", "zebra", "--role", "all", "--include-subagents", "--json").json()) == 5
    assistant = indexed("ask", "zebra", "--role", "assistant", "--json").json()
    assert [(h["session_id"], h["role"]) for h in assistant] == [(S1, "assistant")]


def test_unindexed_text_is_not_found(indexed):
    for word in ("quokka", "mongoose", "frobnicate"):
        res = indexed("ask", word, "--role", "all", "--include-subagents", "--json")
        assert res.code == 0
        assert res.json() == []


def test_filters(indexed, monkeypatch):
    def q(*extra):
        return sessions(indexed("ask", "zebra", *extra, "--json").json())

    assert q("--entrypoint", "sdk-cli") == {S2}
    assert q("--project", "ALPHA") == {S1}
    assert q("--since", "2026-12-05") == {S2}
    assert q("--exclude-session", S2) == {S1}
    assert q("--exclude-session", S1, "--exclude-session", S2) == set()
    monkeypatch.setenv("AI_HISTORY_EXCLUDE_SESSION", S1)
    assert q() == {S2}


def test_limit(indexed):
    assert len(indexed("ask", "zebra", "--limit", "1", "--json").json()) == 1
    assert indexed("ask", "zebra", "--limit", "0").code == 2


def test_bad_since_is_usage_error(indexed):
    assert indexed("ask", "zebra", "--since", "yesterday").code == 2


def test_tokens_are_anded(indexed):
    hits = indexed("ask", "zebra parser", "--json").json()
    assert [h["session_id"] for h in hits] == [S1]


def test_long_prompt_indexed_in_full_and_snippet_cut(indexed):
    hits = indexed("ask", "pangolin", "--json").json()
    assert [h["session_id"] for h in hits] == [S4]
    assert "[pangolin]" in hits[0]["snippet"]
    assert len(hits[0]["snippet"]) <= 300


def test_resume_line_json_and_human(indexed):
    expected = f'cd "D:\\work\\alpha" && claude --resume {S1}'
    hits = indexed("ask", "zebra", "--json").json()
    by_sid = {h["session_id"]: h for h in hits}
    assert by_sid[S1]["resume"] == expected
    for h in hits:
        assert h["resume"] == f'cd "{h["cwd"]}" && claude --resume {h["session_id"]}'
    human = indexed("ask", "zebra")
    assert human.code == 0
    assert expected in human.out


def test_unbalanced_quote_is_safe_by_default_and_error_in_raw(indexed):
    res = indexed("ask", '"zebra', "--json")
    assert res.code == 0 and len(res.json()) == 2
    raw = indexed("ask", '"zebra', "--raw")
    assert raw.code == 2
    assert raw.out == ""
    assert "Traceback" not in raw.err
    assert len(raw.err.strip().splitlines()) == 1


def test_raw_mode_allows_fts_syntax(indexed):
    hits = indexed("ask", "zebra OR walrus", "--raw", "--json").json()
    assert len(hits) == 3


def test_fts_operators_are_literal_by_default(indexed):
    assert indexed("ask", "zebra OR walrus", "--json").json() == []
    assert indexed("ask", "NEAR( zebra*", "--json").code == 0


def test_empty_query_is_usage_error(indexed):
    res = indexed("ask", "   ")
    assert res.code == 2 and "empty" in res.err


def test_no_hits_exit_0(indexed):
    res = indexed("ask", "nothinglikethis")
    assert res.code == 0 and "no matches" in res.out
