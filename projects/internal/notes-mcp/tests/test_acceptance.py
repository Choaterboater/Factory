"""Sentinel acceptance tests: one test (or group) per SPEC.md acceptance criterion.

Written independently of test_server.py; everything goes through the public tools or the
in-process MCP Client unless the criterion is about a pure function.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from mcp import Client

from notes_mcp.server import list_notes, mcp, read_note, search_notes

PROJECT = Path(__file__).resolve().parents[1]
A_BYTES = b"# Alpha\nfirst line\nI ate an apple\nthen a banana\nanother apple today\n"
B_BYTES = b"no heading here\n\nan apple a day\n"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "fx"
    (root / "sub").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (root / "a.md").write_bytes(A_BYTES)
    (root / "sub" / "b.markdown").write_bytes(B_BYTES)
    (root / "sub" / "notes.txt").write_bytes(b"apple\n")
    (root / ".hidden" / "c.md").write_bytes(b"apple\n")
    (root / ".secret.md").write_bytes(b"apple\n")
    (tmp_path / "outside.md").write_bytes(b"# Outside\napple secret\n")
    (tmp_path / "x.md").write_bytes(b"outside x\n")
    monkeypatch.setenv("NOTES_DIR", str(root))
    return root


async def call(name: str, args: dict):
    async with Client(mcp) as c:
        return await c.call_tool(name, args)


# AC3
@pytest.mark.anyio
async def test_ac3_exact_tools_with_descriptions():
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
    assert sorted(t.name for t in tools) == ["list_notes", "read_note", "search_notes"]
    for t in tools:
        assert t.description and t.description.strip(), t.name


# AC4 + AC5
@pytest.mark.anyio
async def test_ac4_ac5_listing(fx: Path):
    r = await call("list_notes", {})
    assert not r.is_error
    sc = r.structured_content
    assert sc["count"] == 2
    assert [n["path"] for n in sc["notes"]] == ["a.md", "sub/b.markdown"]
    assert {n["path"]: n["title"] for n in sc["notes"]} == {"a.md": "Alpha", "sub/b.markdown": "b"}
    for n in sc["notes"]:
        assert isinstance(n["size_bytes"], int) and not isinstance(n["size_bytes"], bool)
        datetime.fromisoformat(n["modified"])
    assert sc["notes"][0]["size_bytes"] == len(A_BYTES)
    # direct function agrees
    direct = list_notes()
    assert [n.path for n in direct.notes] == ["a.md", "sub/b.markdown"]


# AC6
@pytest.mark.anyio
async def test_ac6_subfolder(fx: Path):
    r = await call("list_notes", {"subfolder": "sub"})
    assert [n["path"] for n in r.structured_content["notes"]] == ["sub/b.markdown"]
    assert r.structured_content["count"] == 1
    assert (await call("list_notes", {"subfolder": ".."})).is_error
    assert (await call("list_notes", {"subfolder": str(fx.parent)})).is_error


# AC7
@pytest.mark.anyio
async def test_ac7_read_exact(fx: Path):
    r = await call("read_note", {"path": "a.md"})
    assert not r.is_error
    assert r.structured_content["content"] == A_BYTES.decode()
    assert r.structured_content["title"] == "Alpha"
    assert read_note("a.md").content == A_BYTES.decode()


# AC8
@pytest.mark.anyio
async def test_ac8_read_errors_and_server_survives(fx: Path):
    (fx / "big.md").write_bytes(b"a" * (1024 * 1024 + 10))
    bad = ["missing.md", "../outside.md", str(fx.parent / "outside.md"), "sub/notes.txt", "big.md",
           "sub/../../outside.md", "..\\outside.md"]
    async with Client(mcp) as c:
        for p in bad:
            r = await c.call_tool("read_note", {"path": p})
            assert r.is_error, p
            assert "outside secret" not in str(r.content)
        r = await c.call_tool("read_note", {"path": "big.md"})
        assert re.search(r"1 ?MB|1048576", r.content[0].text), r.content[0].text
        assert not (await c.call_tool("read_note", {"path": "a.md"})).is_error


# AC9 (symlink; also a Windows junction, which needs no privileges)
@pytest.mark.anyio
async def test_ac9_symlink_escape(fx: Path):
    try:
        os.symlink(fx.parent / "outside.md", fx / "link.md")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks not permitted: {exc}")
    assert "link.md" not in [n.path for n in list_notes().notes]
    assert (await call("read_note", {"path": "link.md"})).is_error


@pytest.mark.anyio
@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
async def test_ac9_junction_escape(fx: Path, tmp_path: Path):
    outdir = tmp_path / "outdir"
    outdir.mkdir()
    (outdir / "leak.md").write_bytes(b"leaked apple\n")
    res = subprocess.run(["cmd", "/c", "mklink", "/J", str(fx / "j"), str(outdir)], capture_output=True)
    if res.returncode != 0:
        pytest.skip("mklink /J failed")
    assert all(not n.path.startswith("j/") for n in list_notes().notes)
    assert (await call("read_note", {"path": "j/leak.md"})).is_error
    assert all(not h.path.startswith("j/") for h in search_notes("leaked").results)


# AC10
@pytest.mark.anyio
async def test_ac10_search_apple(fx: Path):
    r = await call("search_notes", {"query": "apple"})
    sc = r.structured_content
    assert [h["path"] for h in sc["results"]] == ["a.md", "sub/b.markdown"]
    assert [h["score"] for h in sc["results"]] == [2, 1]
    assert sc["total_matches"] == 2
    assert [(m["line"], m["text"]) for m in sc["results"][0]["matches"]] == [
        (3, "I ate an apple"), (5, "another apple today")]
    assert [(m["line"], m["text"]) for m in sc["results"][1]["matches"]] == [(3, "an apple a day")]


# AC11
@pytest.mark.anyio
async def test_ac11_case(fx: Path):
    r = await call("search_notes", {"query": "APPLE"})
    assert [h["path"] for h in r.structured_content["results"]] == ["a.md", "sub/b.markdown"]
    r = await call("search_notes", {"query": "APPLE", "case_sensitive": True})
    assert r.structured_content["results"] == [] and r.structured_content["total_matches"] == 0


# AC12
@pytest.mark.anyio
async def test_ac12_and(fx: Path):
    r = await call("search_notes", {"query": "apple banana"})
    assert [h["path"] for h in r.structured_content["results"]] == ["a.md"]


# AC13
@pytest.mark.anyio
async def test_ac13_no_regex_and_blank(fx: Path):
    r = await call("search_notes", {"query": "a.p"})
    assert not r.is_error and r.structured_content["results"] == []
    assert search_notes("a.p").results == []
    assert (await call("search_notes", {"query": "   "})).is_error
    assert (await call("search_notes", {"query": "(["})).structured_content["results"] == []


# AC14
@pytest.mark.anyio
async def test_ac14_max_results(fx: Path):
    r = await call("search_notes", {"query": "apple", "max_results": 1})
    assert len(r.structured_content["results"]) == 1
    assert r.structured_content["total_matches"] == 2
    for n in (0, 101, -1):
        assert (await call("search_notes", {"query": "apple", "max_results": n})).is_error, n


# AC15
@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["unset", "missing", "empty"])
async def test_ac15_notes_dir_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str):
    if mode == "unset":
        monkeypatch.delenv("NOTES_DIR", raising=False)
    elif mode == "missing":
        monkeypatch.setenv("NOTES_DIR", str(tmp_path / "nope"))
    else:
        monkeypatch.setenv("NOTES_DIR", "")
    async with Client(mcp) as c:
        for name, args in [("list_notes", {}), ("read_note", {"path": "a.md"}),
                           ("search_notes", {"query": "apple"})]:
            r = await c.call_tool(name, args)
            assert r.is_error, (mode, name)
            assert "NOTES_DIR" in r.content[0].text, (mode, name)


# AC16
@pytest.mark.anyio
async def test_ac16_resource(fx: Path):
    async with Client(mcp) as c:
        r = await c.read_resource("note://a.md")
        assert r.contents[0].text == A_BYTES.decode()
        with pytest.raises(Exception):  # noqa: B017
            await c.read_resource("note://../x.md")
        with pytest.raises(Exception):  # noqa: B017
            await c.read_resource("note://..%2Fx.md")


# AC17
@pytest.mark.anyio
async def test_ac17_invalid_utf8(fx: Path):
    (fx / "bad.md").write_bytes(b"# Bad \xff\xfe title\napple \x80\x81 broken\n")
    async with Client(mcp) as c:
        lst = await c.call_tool("list_notes", {})
        assert not lst.is_error and "bad.md" in [n["path"] for n in lst.structured_content["notes"]]
        rd = await c.call_tool("read_note", {"path": "bad.md"})
        assert not rd.is_error and "�" in rd.structured_content["content"]
        sr = await c.call_tool("search_notes", {"query": "broken"})
        assert not sr.is_error
        assert [h["path"] for h in sr.structured_content["results"]] == ["bad.md"]


# AC18
def test_ac18_no_print_in_src():
    hits = [f"{p}:{i}" for p in (PROJECT / "src").rglob("*.py")
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if "print(" in line]
    assert hits == []


def test_ac18_stdio_closed_stdin_writes_nothing(tmp_path: Path):
    env = dict(os.environ, NOTES_DIR=str(tmp_path))
    proc = subprocess.run([sys.executable, "-m", "notes_mcp.server"], stdin=subprocess.DEVNULL,
                          capture_output=True, env=env, timeout=30)
    assert proc.stdout == b"", proc.stdout


# AC19 (README part; CI part is checked on the PR)
def test_ac19_readme():
    text = (PROJECT / "README.md").read_text(encoding="utf-8")
    for needle in ("list_notes", "read_note", "search_notes", "note://", "NOTES_DIR"):
        assert needle in text, needle
    assert re.search(r'"env"\s*:\s*\{\s*"NOTES_DIR"', text)
    assert (PROJECT.parents[2] / ".github" / "workflows" / "internal-notes-mcp.yml").is_file()


# Definitions + F1 (round 2): hidden notes must not be readable through Windows 8.3 short names
def _short_names(folder: Path) -> dict[str, str]:
    """Map long name -> 8.3 short name for entries in ``folder`` (empty if 8.3 names are off)."""
    out = subprocess.run(["cmd", "/c", "dir", "/x", "/a", str(folder)], capture_output=True, text=True).stdout
    names = {}
    for line in out.splitlines():
        m = re.match(r"^\S+\s+\S+\s+\S+\s+(?:<DIR>|[\d,]+)\s+(\S+~\d\S*)\s+(.+)$", line)
        if m:
            names[m.group(2).strip()] = m.group(1)
    return names


@pytest.mark.anyio
@pytest.mark.skipif(sys.platform != "win32", reason="8.3 short names are Windows-only")
async def test_hidden_notes_not_readable_via_short_names(fx: Path):
    short = _short_names(fx)
    if ".secret.md" not in short or ".hidden" not in short:
        pytest.skip("volume has no 8.3 short names")
    async with Client(mcp) as c:
        for p in (short[".secret.md"], f"{short['.hidden']}/c.md"):
            r = await c.call_tool("read_note", {"path": p})
            assert r.is_error, f"hidden note readable via short name {p!r}: {r.structured_content}"
            with pytest.raises(Exception):  # noqa: B017
                await c.read_resource(f"note://{p}")


# F1 (round 2): an unreadable note is a clear tool error and does not break listing or search
@pytest.mark.anyio
@pytest.mark.skipif(sys.platform != "win32", reason="uses icacls")
async def test_unreadable_note_clear_error(fx: Path):
    locked = fx / "locked.md"
    locked.write_bytes(b"# Locked\napple\n")
    user = os.environ.get("USERNAME", "")
    if subprocess.run(["icacls", str(locked), "/deny", f"{user}:(R)"], capture_output=True).returncode:
        pytest.skip("icacls deny failed")
    try:
        if os.access(locked, os.R_OK) and _readable(locked):
            pytest.skip("deny ACL not effective (admin?)")
        async with Client(mcp) as c:
            lst = await c.call_tool("list_notes", {})
            assert not lst.is_error
            assert {"a.md", "sub/b.markdown"} <= {n["path"] for n in lst.structured_content["notes"]}
            rd = await c.call_tool("read_note", {"path": "locked.md"})
            assert rd.is_error and "locked.md" in rd.content[0].text
            assert "Traceback" not in rd.content[0].text
            sr = await c.call_tool("search_notes", {"query": "apple"})
            assert not sr.is_error and sr.structured_content["total_matches"] == 2
    finally:
        subprocess.run(["icacls", str(locked), "/remove:d", user], capture_output=True)


def _readable(p: Path) -> bool:
    try:
        p.read_bytes()
    except OSError:
        return False
    return True


# Round 3: re-check the round-2 fixes with different data and new edge inputs


@pytest.mark.anyio
@pytest.mark.skipif(sys.platform != "win32", reason="8.3 short names are Windows-only")
async def test_nested_hidden_entries_not_reachable_via_short_names(fx: Path):
    """Hidden entries one level down (not at the root), with long names that get ~1 aliases."""
    (fx / "sub" / ".private-drafts").mkdir()
    (fx / "sub" / ".private-drafts" / "plan.md").write_bytes(b"# Plan\nkiwi\n")
    (fx / "sub" / ".draft-meeting-notes.md").write_bytes(b"# Draft\nkiwi\n")
    short = _short_names(fx / "sub")
    if ".private-drafts" not in short or ".draft-meeting-notes.md" not in short:
        pytest.skip("volume has no 8.3 short names")
    folder, note = short[".private-drafts"], short[".draft-meeting-notes.md"]
    async with Client(mcp) as c:
        for p in (f"sub/{note}", f"SUB/{note.lower()}", f"sub/{folder}/plan.md", "sub\\" + folder + "\\PLAN.MD"):
            r = await c.call_tool("read_note", {"path": p})
            assert r.is_error, f"hidden note readable via {p!r}: {r.structured_content}"
            with pytest.raises(Exception):  # noqa: B017
                await c.read_resource(f"note://{p.replace(chr(92), '/')}")
        lst = await c.call_tool("list_notes", {"subfolder": f"sub/{folder}"})
        assert lst.is_error, lst.structured_content
        sr = await c.call_tool("search_notes", {"query": "kiwi"})
        assert not sr.is_error and sr.structured_content["total_matches"] == 0


@pytest.mark.anyio
@pytest.mark.parametrize(
    "path",
    ["CON.md", "sub/NUL.md", "a.md.", "a.md ", "a.md::$DATA", "a.md:x", "sub./b.markdown", "COM1.markdown"],
)
async def test_windows_aliases_and_device_names_are_clean_errors(fx: Path, path: str):
    async with Client(mcp) as c:
        r = await c.call_tool("read_note", {"path": path})
        if not r.is_error:  # only acceptable outcome: it is the real a.md, under its canonical path
            assert r.structured_content["path"] == "a.md", (path, r.structured_content)
        else:
            assert "Traceback" not in r.content[0].text
        ok = await c.call_tool("read_note", {"path": "a.md"})
        assert not ok.is_error


@pytest.mark.anyio
@pytest.mark.parametrize("value", [2**63, 2**64 + 1, -(2**63) - 1, 10**30])
async def test_max_results_oversized_ints_are_tool_errors(fx: Path, value: int):
    r = await call("search_notes", {"query": "apple", "max_results": value})
    assert r.is_error, r.structured_content


@pytest.mark.anyio
async def test_list_subfolder_casing_and_trailing_slash(fx: Path):
    """Different casing / separators for a subfolder give the same canonical listing as list_notes()."""
    (fx / "Projects" / "Q4").mkdir(parents=True)
    (fx / "Projects" / "Q4" / "Plan.MD").write_bytes(b"# Q4 plan\n")
    async with Client(mcp) as c:
        for sub in ("projects/q4", "PROJECTS\\Q4\\", "./Projects/./q4/"):
            r = await c.call_tool("list_notes", {"subfolder": sub})
            assert not r.is_error, (sub, r.content)
            assert [n["path"] for n in r.structured_content["notes"]] == ["Projects/Q4/Plan.MD"], sub
        rd = await c.call_tool("read_note", {"path": "projects/q4/plan.md"})
        assert not rd.is_error and rd.structured_content["path"] == "Projects/Q4/Plan.MD"
        assert rd.structured_content["title"] == "Q4 plan"


@pytest.mark.anyio
async def test_search_line_numbers_with_crlf_and_cr(fx: Path):
    (fx / "mixed.md").write_bytes(b"one\r\ntwo mango\rthree\x0cfour\nfive MANGO\n")
    r = await call("search_notes", {"query": "mango"})
    hit = r.structured_content["results"][0]
    assert hit["path"] == "mixed.md" and hit["score"] == 2
    assert [m["line"] for m in hit["matches"]] == [2, 4]


# Round 4: re-test the round-3 mtime fix with my own data (nested note, subfolder listing, real files).


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mtime", "expected"),
    [
        (-0.5, "1969-12-31T23:59:59.500000+00:00"),
        (-86400 * 365.0, "1969-01-01T00:00:00+00:00"),
        (253402300800.0, "9999-12-31T23:59:59.999999+00:00"),  # first second of year 10000: clamped
        (float("nan"), "1970-01-01T00:00:00+00:00"),
    ],
)
async def test_odd_mtime_on_nested_note_all_entry_points(
    fx: Path, monkeypatch: pytest.MonkeyPatch, mtime: float, expected: str
):
    """Fake the stat result so this fails on every OS if the fix regresses (not just on Windows)."""
    from types import SimpleNamespace

    from notes_mcp import notes

    real = notes.note_stat

    def fake(note):
        st = real(note)
        return SimpleNamespace(st_size=st.st_size, st_mtime=mtime) if note.path == "sub/b.markdown" else st

    monkeypatch.setattr(notes, "note_stat", fake)
    async with Client(mcp) as c:
        for args in ({}, {"subfolder": "sub"}, {"subfolder": "SUB"}):
            r = await c.call_tool("list_notes", args)
            assert not r.is_error, (args, r.content)
            by_path = {n["path"]: n for n in r.structured_content["notes"]}
            assert "sub/b.markdown" in by_path, args
            assert by_path["sub/b.markdown"]["modified"] == expected
            for n in by_path.values():
                datetime.fromisoformat(n["modified"])
        assert r.structured_content["count"] == 1
        rd = await c.call_tool("read_note", {"path": "sub/b.markdown"})
        assert not rd.is_error, rd.content
        assert rd.structured_content["modified"] == expected
        assert rd.structured_content["content"] == B_BYTES.decode()
        s = await c.call_tool("search_notes", {"query": "apple"})
        assert not s.is_error and s.structured_content["total_matches"] == 2


def test_normal_mtime_format_unchanged(fx: Path):
    """The fix must keep the ISO 8601 UTC string the old fromtimestamp code produced for normal times."""
    from datetime import UTC

    os.utime(fx / "a.md", (1_765_000_000.25, 1_765_000_000.25))
    item = next(n for n in list_notes().notes if n.path == "a.md")
    assert item.modified == datetime.fromtimestamp(1_765_000_000.25, tz=UTC).isoformat()
    assert read_note("a.md").modified == item.modified


@pytest.mark.anyio
@pytest.mark.parametrize("mtime", [-1.0, -3 * 86400.0, 253402300800.0 + 86400])
async def test_real_file_out_of_range_mtime(fx: Path, mtime: float):
    """Real files with pre-1970 / post-9999 times (skip if the filesystem refuses the value)."""
    odd = fx / "sub" / "odd.md"
    odd.write_bytes(b"# Odd\napple\n")
    try:
        os.utime(odd, (mtime, mtime))
    except (OSError, OverflowError, ValueError):
        pytest.skip("filesystem refuses this timestamp")
    async with Client(mcp) as c:
        r = await c.call_tool("list_notes", {})
        assert not r.is_error, r.content
        assert [n["path"] for n in r.structured_content["notes"]] == ["a.md", "sub/b.markdown", "sub/odd.md"]
        for n in r.structured_content["notes"]:
            datetime.fromisoformat(n["modified"])
        rd = await c.call_tool("read_note", {"path": "SUB/ODD.md"} if sys.platform == "win32" else {"path": "sub/odd.md"})
        assert not rd.is_error, rd.content
        assert rd.structured_content["path"] == "sub/odd.md"
        assert rd.structured_content["title"] == "Odd"
        datetime.fromisoformat(rd.structured_content["modified"])


# F2 / F4 / AC4 / AC10 (round 5): directory loops inside NOTES_DIR must not duplicate notes or hang.
# SPEC: list_notes returns each note once (count == number of notes), search score counts each file once.
def _junction(link: Path, target: Path) -> None:
    res = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if res.returncode != 0:
        pytest.skip(f"mklink /J failed: {res.stderr!r}")


_LOOP_PROBE = (
    "import json; from notes_mcp.server import list_notes, search_notes; "
    "l = list_notes(); s = search_notes('apple'); "
    "print(json.dumps({'paths': [n.path for n in l.notes], 'count': l.count, "
    "'total': s.total_matches, 'hits': [(h.path, h.score) for h in s.results]}))"
)


def _run_loop_probe(root: Path, timeout: float = 30) -> dict:
    import json

    env = {**os.environ, "NOTES_DIR": str(root)}
    try:
        res = subprocess.run(
            [sys.executable, "-c", _LOOP_PROBE], capture_output=True, text=True, env=env, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"list_notes/search_notes did not finish within {timeout}s (directory loop)")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_one_junction_loop_lists_each_note_once(fx: Path):
    _junction(fx / "sub" / "loop", fx)
    out = _run_loop_probe(fx)
    assert out["paths"] == ["a.md", "sub/b.markdown"]
    assert out["count"] == 2
    assert out["total"] == 2
    assert out["hits"] == [["a.md", 2], ["sub/b.markdown", 1]]


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_two_junction_loops_finish_and_list_each_note_once(fx: Path):
    _junction(fx / "sub" / "loop", fx)
    _junction(fx / "sub" / "loop2", fx)
    out = _run_loop_probe(fx)
    assert out["paths"] == ["a.md", "sub/b.markdown"]
    assert out["total"] == 2


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_symlink_loop_lists_each_note_once(fx: Path):
    try:
        os.symlink(fx, fx / "sub" / "loop", target_is_directory=True)
        os.symlink(fx, fx / "sub" / "loop2", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted")
    out = _run_loop_probe(fx)
    assert out["paths"] == ["a.md", "sub/b.markdown"]
    assert out["total"] == 2



# F2 / F4 / AC4 / AC10 (round 6): the loop guard must not hide a real folder behind an alias to it.
# A directory symlink or junction inside NOTES_DIR that points at a real subfolder and sorts before it
# ("aaa" -> "sub") must not drop the real folder's notes. Before the round-4 loop guard, "sub/b.markdown"
# was listed in this layout (os.walk does not descend directory symlinks).
@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_symlink_alias_does_not_hide_real_folder(fx: Path):
    try:
        os.symlink(fx / "sub", fx / "aaa", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted")
    out = _run_loop_probe(fx)
    assert "sub/b.markdown" in out["paths"], out
    assert out["total"] >= 2, out


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_junction_alias_does_not_hide_real_folder(fx: Path):
    _junction(fx / "aaa", fx / "sub")
    out = _run_loop_probe(fx)
    assert "sub/b.markdown" in out["paths"], out
    assert ["sub/b.markdown", 1] in out["hits"], out


# Round 5 fix: listing *through* an alias (subfolder="aaa", aaa -> sub) must still walk the nested
# real folders under it. Comparing a child's real path with its abspath (rather than with its
# parent's real path + name) would treat every child of an alias as an alias and drop it.
@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_listing_through_alias_subfolder_keeps_nested_folders(fx: Path):
    import json

    (fx / "sub" / "deep").mkdir()
    (fx / "sub" / "deep" / "c.md").write_text("# C\napple\n", encoding="utf-8")
    try:
        os.symlink(fx / "sub", fx / "aaa", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted")
    probe = (
        "import json; from notes_mcp.server import list_notes; "
        "print(json.dumps([n.path for n in list_notes(subfolder='aaa').notes]))"
    )
    env = {**os.environ, "NOTES_DIR": str(fx)}
    res = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=env, timeout=30)
    assert res.returncode == 0, res.stderr
    assert "aaa/deep/c.md" in json.loads(res.stdout)
