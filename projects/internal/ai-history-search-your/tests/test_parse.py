import json

from ai_history_search_your.parse import parse_line, parse_lines


def line(obj) -> bytes:
    return json.dumps(obj).encode()


def test_bad_lines_are_counted_not_raised():
    res = parse_lines([b"not json", b"[1, 2, 3]", b"\xff\xfe junk", b'{"type":"user"', b"   ", b""])
    assert res.bad_lines == 4
    assert res.messages == []


def test_parse_line_rejects_non_objects_and_bad_utf8():
    assert parse_line(b'"a string"') is None
    assert parse_line(b"\xff") is None
    assert parse_line(b'{"type": "x"}') == {"type": "x"}


def test_user_str_and_list_content():
    res = parse_lines([
        line({"type": "user", "sessionId": "s", "message": {"content": "hello there"}}),
        line({"type": "user", "sessionId": "s", "message": {"content": [
            {"type": "text", "text": "a"}, {"type": "image", "source": {}}, {"type": "text", "text": "b"},
        ]}}),
        line({"type": "user", "sessionId": "s", "message": {"content": [
            {"type": "tool_result", "content": "hidden"}]}}),
        line({"type": "user", "sessionId": "s", "message": {"content": "   "}}),
    ])
    assert res.records["user"] == 4
    assert [m.text for m in res.messages] == ["hello there", "a\nb"]


def test_assistant_text_tools_and_thinking():
    res = parse_lines([line({
        "type": "assistant", "sessionId": "s", "timestamp": "t1", "isSidechain": True,
        "message": {"content": [
            {"type": "thinking", "thinking": "secret"},
            {"type": "text", "text": "visible"},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "b.py"}},
            {"type": "tool_use", "name": "NotebookEdit", "input": {"notebook_path": "c.ipynb"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "pwd"}},
            {"type": "tool_use", "name": "Read", "input": {"file_path": "d.py"}},
        ]},
    })])
    assert [m.text for m in res.messages] == ["visible"]
    assert res.messages[0].is_sidechain is True
    assert [(e.path, e.tool) for e in res.edits] == [
        ("a.py", "Edit"), ("b.py", "Write"), ("c.ipynb", "NotebookEdit")]
    assert res.bash_calls["s"] == 2


def test_titles_last_one_wins_and_unknown_types():
    res = parse_lines([
        line({"type": "custom-title", "customTitle": "old", "sessionId": "s"}),
        line({"type": "custom-title", "customTitle": "new", "sessionId": "s"}),
        line({"type": "ai-title", "aiTitle": "ai", "sessionId": "s"}),
        line({"type": "cost-state"}),
        line({"no_type": True}),
        line({"type": 5}),
    ])
    assert res.titles == {("s", "custom-title"): "new", ("s", "ai-title"): "ai"}
    assert res.records == {"custom-title": 2, "ai-title": 1}
    assert res.other_types == {"cost-state": 1, "<none>": 2}
    assert res.bad_lines == 0


def test_message_metadata_comes_from_record_not_filename():
    res = parse_lines([line({
        "type": "user", "sessionId": "abc", "timestamp": "2026-01-01T00:00:00Z", "cwd": "C:\\x",
        "gitBranch": "dev", "entrypoint": "sdk-cli", "isSidechain": False,
        "message": {"content": "q"},
    })])
    m = res.messages[0]
    assert (m.session_id, m.timestamp, m.cwd, m.git_branch, m.entrypoint, m.is_sidechain) == (
        "abc", "2026-01-01T00:00:00Z", "C:\\x", "dev", "sdk-cli", False)
