import os
from datetime import datetime
from pathlib import Path

import pytest
from mcp import Client

from conftest import A_TEXT
from notes_mcp import notes
from notes_mcp.server import list_notes, mcp, read_note, search_notes


def _ids(result):
    return [r.path for r in result.results]


# ---------- direct function tests ----------


def test_list_notes_function(notes_dir: Path):
    result = list_notes()
    assert result.count == 2
    assert [n.path for n in result.notes] == ["a.md", "sub/b.markdown"]
    titles = {n.path: n.title for n in result.notes}
    assert titles == {"a.md": "Alpha", "sub/b.markdown": "b"}
    for n in result.notes:
        assert isinstance(n.size_bytes, int) and n.size_bytes > 0
        assert datetime.fromisoformat(n.modified).tzinfo is not None


def test_list_notes_subfolder(notes_dir: Path):
    assert [n.path for n in list_notes(subfolder="sub").notes] == ["sub/b.markdown"]


@pytest.mark.parametrize("bad", ["..", "../", "sub/../..", "/etc", "missing", ".hidden"])
def test_list_notes_bad_subfolder(notes_dir: Path, bad: str):
    with pytest.raises(Exception, match=r"(?i)not allowed|not found|hidden|absolute"):
        list_notes(subfolder=bad)


def test_read_note_function(notes_dir: Path):
    note = read_note("a.md")
    assert note.content == A_TEXT
    assert note.title == "Alpha"
    assert note.size_bytes == len(A_TEXT.encode())


def test_read_note_backslash_path(notes_dir: Path):
    assert read_note("sub\\b.markdown").path == "sub/b.markdown"


def test_search_function(notes_dir: Path):
    result = search_notes("apple")
    assert _ids(result) == ["a.md", "sub/b.markdown"]
    assert [r.score for r in result.results] == [2, 1]
    assert result.total_matches == 2
    assert [(m.line, m.text) for m in result.results[0].matches] == [
        (3, "I like apple pie."),
        (5, "another apple here"),
    ]
    assert [m.line for m in result.results[1].matches] == [2]


def test_search_case_sensitivity(notes_dir: Path):
    assert _ids(search_notes("APPLE")) == ["a.md", "sub/b.markdown"]
    assert search_notes("APPLE", case_sensitive=True).results == []


def test_search_and_semantics(notes_dir: Path):
    assert _ids(search_notes("apple banana")) == ["a.md"]


def test_search_is_not_regex(notes_dir: Path):
    assert search_notes("a.p").results == []


def test_search_max_results(notes_dir: Path):
    result = search_notes("apple", max_results=1)
    assert _ids(result) == ["a.md"] and result.total_matches == 2


def test_search_limits_matches_and_line_length(notes_dir: Path):
    long_line = "zebra " + "x" * 500
    (notes_dir / "z.md").write_text("\n".join([long_line] * 5))
    hit = search_notes("zebra").results[0]
    assert hit.score == 5 and len(hit.matches) == 3
    assert all(len(m.text) == 200 for m in hit.matches)


def test_title_helper():
    assert notes.note_title("intro\n# Real Title \n# Second", "x/y.md") == "Real Title"
    assert notes.note_title("## not h1\n#nospace", "x/y.md") == "y"


def test_invalid_utf8(notes_dir: Path):
    (notes_dir / "bad.md").write_bytes(b"# Bad\xff\xfe\nkiwi \xc3\x28 fruit\n")
    assert "bad.md" in [n.path for n in list_notes().notes]
    assert "�" in read_note("bad.md").content
    assert _ids(search_notes("kiwi")) == ["bad.md"]


def test_search_skips_oversized_notes(notes_dir: Path):
    (notes_dir / "big.md").write_bytes(b"apple " * (notes.MAX_NOTE_BYTES // 6 + 10))
    assert "big.md" not in _ids(search_notes("apple"))
    assert "big.md" in [n.path for n in list_notes().notes]


# ---------- through the MCP client ----------


@pytest.mark.anyio
async def test_list_tools():
    async with Client(mcp) as client:
        tools = (await client.list_tools()).tools
        assert sorted(t.name for t in tools) == ["list_notes", "read_note", "search_notes"]
        assert all(t.description and t.description.strip() for t in tools)


@pytest.mark.anyio
async def test_list_notes_over_mcp(notes_dir: Path):
    async with Client(mcp) as client:
        result = await client.call_tool("list_notes", {})
        assert not result.is_error
        assert result.structured_content["count"] == 2
        assert [n["path"] for n in result.structured_content["notes"]] == ["a.md", "sub/b.markdown"]

        sub = await client.call_tool("list_notes", {"subfolder": "sub"})
        assert [n["path"] for n in sub.structured_content["notes"]] == ["sub/b.markdown"]

        bad = await client.call_tool("list_notes", {"subfolder": ".."})
        assert bad.is_error


@pytest.mark.anyio
async def test_read_note_over_mcp(notes_dir: Path):
    async with Client(mcp) as client:
        result = await client.call_tool("read_note", {"path": "a.md"})
        assert not result.is_error
        assert result.structured_content["content"] == A_TEXT
        assert result.structured_content["title"] == "Alpha"


@pytest.mark.anyio
async def test_read_note_errors_over_mcp(notes_dir: Path, tmp_path: Path):
    (notes_dir / "huge.md").write_bytes(b"x" * (notes.MAX_NOTE_BYTES + 1))
    bad_paths = [
        "missing.md",
        "../outside.md",
        str(tmp_path / "outside.md"),
        "/outside.md",
        "sub/notes.txt",
        ".secret.md",
        "huge.md",
        "",
    ]
    async with Client(mcp) as client:
        for bad in bad_paths:
            result = await client.call_tool("read_note", {"path": bad})
            assert result.is_error, bad
            assert result.content and result.content[0].text, bad
        # the server keeps answering after errors
        ok = await client.call_tool("read_note", {"path": "a.md"})
        assert not ok.is_error
    huge = await _call_text("read_note", {"path": "huge.md"})
    assert "1 MB" in huge


async def _call_text(tool: str, args: dict) -> str:
    async with Client(mcp) as client:
        result = await client.call_tool(tool, args)
        return result.content[0].text


@pytest.mark.anyio
async def test_search_over_mcp(notes_dir: Path):
    async with Client(mcp) as client:
        result = await client.call_tool("search_notes", {"query": "apple"})
        assert not result.is_error
        sc = result.structured_content
        assert [r["path"] for r in sc["results"]] == ["a.md", "sub/b.markdown"]
        assert [r["score"] for r in sc["results"]] == [2, 1]
        assert sc["total_matches"] == 2

        for args in ({"query": "   "}, {"query": "apple", "max_results": 0}, {"query": "apple", "max_results": 101}):
            assert (await client.call_tool("search_notes", args)).is_error, args


@pytest.mark.anyio
@pytest.mark.parametrize("value", [None, "does-not-exist"])
async def test_missing_notes_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value):
    if value is None:
        monkeypatch.delenv("NOTES_DIR", raising=False)
    else:
        monkeypatch.setenv("NOTES_DIR", str(tmp_path / value))
    calls = [("list_notes", {}), ("read_note", {"path": "a.md"}), ("search_notes", {"query": "x"})]
    async with Client(mcp) as client:
        for tool, args in calls:
            result = await client.call_tool(tool, args)
            assert result.is_error
            assert "NOTES_DIR" in result.content[0].text


@pytest.mark.anyio
async def test_note_resource(notes_dir: Path):
    async with Client(mcp) as client:
        templates = (await client.list_resource_templates()).resource_templates
        assert any(t.uri_template.startswith("note://") for t in templates)

        result = await client.read_resource("note://a.md")
        assert result.contents[0].text == A_TEXT

        nested = await client.read_resource("note://sub/b.markdown")
        assert "one apple" in nested.contents[0].text

        for bad in ("note://../x.md", "note://../outside.md", "note://sub/notes.txt", "note://missing.md"):
            with pytest.raises(Exception):  # noqa: B017 - any protocol error is fine
                await client.read_resource(bad)


def _symlink_or_skip(link: Path, target: Path):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks not permitted here: {exc}")


@pytest.mark.anyio
async def test_symlink_outside_is_refused(notes_dir: Path, tmp_path: Path):
    _symlink_or_skip(notes_dir / "link.md", tmp_path / "outside.md")
    assert "link.md" not in [n.path for n in list_notes().notes]
    async with Client(mcp) as client:
        assert (await client.call_tool("read_note", {"path": "link.md"})).is_error
