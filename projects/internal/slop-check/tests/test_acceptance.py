"""Acceptance tests (Sentinel): one or more per SPEC.md criterion.

Most run the installed `slop-check` console script in a subprocess with `PYTHONIOENCODING`
removed, so the real stdout setup (cp1252 pipes on Windows) is exercised, not pytest's capture.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from slop_check import core
from slop_check.cli import build_parser, main
from slop_check.markdown import mask_markdown
from slop_check.rules import CATEGORIES, RULES, compile_rule

PROJECT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
EXE = shutil.which("slop-check", path=str(Path(sys.executable).parent))


def run(*args: str, cwd: Path | None = None, stdin: bytes | None = None):
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    cmd = [EXE] if EXE else [sys.executable, "-m", "slop_check"]
    p = subprocess.run(
        [*cmd, *args], cwd=cwd or PROJECT, env=env, input=stdin, capture_output=True, timeout=60
    )
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="")
    return p


@pytest.fixture
def x3(tmp_path):
    # Exactly 3 findings: delve, plethora, in-conclusion.
    write(tmp_path, "x.md", "Let us delve.\n\nA plethora here.\n\nIn conclusion, bye.\n")
    return tmp_path


def test_console_script_installed():
    assert EXE is not None, "slop-check console script not found next to the interpreter"


# AC 1 ------------------------------------------------------------------------------------
def test_ac1_ruff_and_compileall():
    assert subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=PROJECT).returncode == 0
    assert subprocess.run([sys.executable, "-m", "compileall", "-q", "src"], cwd=PROJECT).returncode == 0


# AC 3 ------------------------------------------------------------------------------------
def test_ac3_template_commands_gone():
    pat = re.compile(r"greet|file_report")
    me = Path(__file__).resolve()
    for root in ("src", "tests"):
        for f in (PROJECT / root).rglob("*.py"):
            if f.resolve() == me:
                continue
            assert not pat.search(f.read_text(encoding="utf-8")), f


def _one_sentence(s: str) -> bool:
    s = s.strip()
    return bool(s) and s.endswith(".") and not s.endswith("It'") and s.count(". ") == 0


def test_ac3_descriptions_are_complete_sentences():
    meta = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    import slop_check

    readme = (PROJECT / "README.md").read_text(encoding="utf-8").splitlines()
    tagline = next(line for line in readme[1:] if line.strip())
    for s in (meta["description"], slop_check.__doc__, build_parser().description, tagline):
        assert _one_sentence(s), repr(s)


# AC 4 ------------------------------------------------------------------------------------
def test_ac4_no_runtime_dependencies():
    meta = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert meta["dependencies"] == []


# AC 5 ------------------------------------------------------------------------------------
def test_ac5_version_and_help_via_console_script():
    rc, out, _ = run("--version")
    assert rc == 0 and out.strip() == "slop-check 0.1.0"
    rc, out, _ = run("--help")
    assert rc == 0
    for opt in ("--json", "--max", "--ignore", "--strict", "--list-rules"):
        assert opt in out


# AC 6 ------------------------------------------------------------------------------------
def test_ac6_list_rules_count_and_table():
    rc, out, err = run("--list-rules")
    assert rc == 0 and err == ""
    lines = [line for line in out.splitlines() if line.strip()]
    assert 60 <= len(lines) <= 100
    assert len(lines) == len(RULES)
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    kebab = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    assert len(CATEGORIES) == 7
    for r in RULES:
        assert kebab.match(r.id), r.id
        assert r.category in CATEGORIES
        assert r.suggestion.strip()
        compile_rule(r)  # every pattern compiles
    by_id = {r.id: r for r in RULES}
    assert by_id["em-dash"].default_on is False
    assert by_id["rule-of-three"].default_on is False
    assert sum(1 for r in RULES if not r.default_on) == 2


# AC 7 ------------------------------------------------------------------------------------
def test_ac7_provenance_comment_at_top():
    text = (PROJECT / "src/slop_check/rules.py").read_text(encoding="utf-8")
    head = text.split('"""', 1)[0]
    assert head.startswith("#")
    low = head.lower()
    assert "original" in low and "slopsans" in low and "licence" in low


# AC 8 ------------------------------------------------------------------------------------
def test_ac8_positions_human_and_json(tmp_path):
    line = "We will delve into the rich tapestry of options."
    write(tmp_path, "p.md", f"# Title\n\n{line}\n")
    dcol, rcol = line.find("delve") + 1, line.find("rich") + 1
    assert (dcol, rcol) == (9, 24)
    rc, out, _ = run("p.md", cwd=tmp_path)
    assert rc == 1
    assert f"p.md:3:{dcol}: delve: delve" in out
    assert f"p.md:3:{rcol}: rich-tapestry: rich tapestry" in out
    rc, out, err = run("p.md", "--json", cwd=tmp_path)
    doc = json.loads(out)
    got = {(f["rule"], f["line"], f["col"]) for f in doc["files"][0]["findings"]}
    assert {("delve", 3, 9), ("rich-tapestry", 3, 24)} <= got
    assert next(r for r in RULES if r.id == "rich-tapestry")


# AC 9 ------------------------------------------------------------------------------------
def test_ac9_case_and_whole_words():
    ids = lambda t: {f.rule for f in core.check_text(t)}  # noqa: E731
    assert "delve" in ids("WE DELVE.")
    assert ids("delvery and tapestryish and rich tapestryish") == set()
    fs = core.check_text("x\nthe rich\ntapestry here")
    f = next(f for f in fs if f.rule == "rich-tapestry")
    assert (f.line, f.col) == (2, 5)


def test_ac9_wrap_across_crlf_line_break():
    fs = core.check_text("the rich\r\n   tapestry\r\n")
    assert [(f.rule, f.line, f.col) for f in fs] == [("rich-tapestry", 1, 5)]


# AC 10 -----------------------------------------------------------------------------------
def test_ac10_fixture_holds_phrases_but_reports_zero():
    raw = (FIXTURES / "all_in_code.md").read_text(encoding="utf-8")
    # The fixture really does contain >= 5 distinct flagged phrases (if unmasked).
    hit = {r.id for r in RULES if r.default_on and compile_rule(r).search(raw)}
    assert len(hit) >= 5, hit
    for marker in ("---\n", "```", "~~~", "\n    ", "`", "<!--", "](http", "<https://"):
        assert marker in raw, marker
    rc, out, err = run("tests/fixtures/all_in_code.md")
    assert rc == 0, out
    assert out.strip().endswith("0 finding(s) in 1 file(s); max 0: OK")


# AC 11 -----------------------------------------------------------------------------------
def test_ac11_heading_link_text_list_item_flagged():
    text = "# We delve in\n\nSee [delve here](https://x.y) now.\n\n- a plethora of things\n"
    got = {(f.rule, f.line) for f in core.check_text(text)}
    assert {("delve", 1), ("delve", 3), ("plethora", 5)} <= got


# AC 12 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("path", sorted(FIXTURES.iterdir()), ids=lambda p: p.name)
def test_ac12_mask_preserves_length_and_newlines(path):
    s = path.read_bytes().decode("utf-8", "replace")
    m = mask_markdown(s)
    assert len(m) == len(s)
    assert [i for i, c in enumerate(m) if c == "\n"] == [i for i, c in enumerate(s) if c == "\n"]


# AC 13 -----------------------------------------------------------------------------------
def test_ac13_budget_exit_codes(x3):
    assert run("x.md", cwd=x3)[0] == 1
    assert run("x.md", "--max", "3", cwd=x3)[0] == 0
    assert run("x.md", "--max", "2", cwd=x3)[0] == 1
    rc, out, err = run("x.md", "--max", "-1", cwd=x3)
    assert rc == 2 and err.strip() and out == ""
    rc, _, err = run("x.md", "--max", "abc", cwd=x3)
    assert rc == 2 and err.strip()


# AC 14 -----------------------------------------------------------------------------------
def test_ac14_json_shape_and_empty_stderr(x3):
    rc, out, err = run("x.md", "--json", cwd=x3)
    assert rc == 1 and err == ""
    doc = json.loads(out)
    assert set(doc) == {"files", "total", "max", "ok"}
    assert doc["total"] == 3 and doc["max"] == 0 and doc["ok"] is False
    assert [f["path"] for f in doc["files"]] == ["x.md"]
    for f in doc["files"][0]["findings"]:
        assert set(f) == {"line", "col", "rule", "category", "match", "suggestion"}
    rc, out, _ = run("x.md", "--json", "--max", "3", cwd=x3)
    assert rc == 0 and json.loads(out)["ok"] is True


# AC 15 -----------------------------------------------------------------------------------
def test_ac15_missing_path(tmp_path):
    write(tmp_path, "good.md", "We delve.\n")
    rc, out, err = run("nope.md", "good.md", cwd=tmp_path)
    assert rc == 2
    assert err.startswith("error: nope.md: ")
    assert "good.md:1:4: delve" in out
    rc, out, err = run("nope.md", "good.md", "--json", cwd=tmp_path)
    assert rc == 2 and "error: nope.md: " in err
    assert [f["path"] for f in json.loads(out)["files"]] == ["good.md"]


# AC 16 -----------------------------------------------------------------------------------
def test_ac16_directory_walk(tmp_path):
    body = "We delve.\n"
    for name in ("d/a.md", "d/sub/b.MARKDOWN", "d/notes.txt", "d/.hidden/c.md", "d/node_modules/d.md"):
        write(tmp_path, name, body)
    outs = []
    for _ in range(2):
        rc, out, _ = run("d", "--json", cwd=tmp_path)
        outs.append(out)
        assert rc == 1
    assert outs[0] == outs[1]
    paths = [f["path"] for f in json.loads(outs[0])["files"]]
    assert paths == ["d/a.md", "d/sub/b.MARKDOWN"]
    rc, out, _ = run("d", cwd=tmp_path)
    assert "d/sub/b.MARKDOWN:1:4: delve" in out and "\\" not in out


# AC 17 -----------------------------------------------------------------------------------
def test_ac17_stdin_in_process(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("We delve.\n"))
    assert main(["-"]) == 1
    assert "<stdin>:1:4: delve" in capsys.readouterr().out


def test_ac17_stdin_subprocess():
    rc, out, _ = run("-", "--json", stdin=b"Fine text.\nWe delve.\n")
    doc = json.loads(out)
    assert rc == 1 and doc["files"][0]["path"] == "<stdin>"
    assert doc["files"][0]["findings"][0]["line"] == 2


# AC 18 -----------------------------------------------------------------------------------
def _rules_lines(text, ignore=()):
    return [(f.rule, f.line) for f in core.check_text(text, ignore=ignore)]


def test_ac18_ignore_line_same_line_only():
    t = "We delve. <!-- slop-check: ignore-line -->\nWe delve.\n"
    assert _rules_lines(t) == [("delve", 2)]


def test_ac18_ignore_next_line_only():
    t = "We delve.\n<!--slop-check:ignore-next-line-->\nWe delve.\nWe delve.\n"
    assert _rules_lines(t) == [("delve", 1), ("delve", 4)]


def test_ac18_off_on_region():
    t = "delve\n<!--  slop-check: off  -->\ndelve\nplethora\n<!-- slop-check: on -->\ndelve\n"
    assert _rules_lines(t) == [("delve", 1), ("delve", 6)]


def test_ac18_ignore_rule_id_cli(tmp_path):
    write(tmp_path, "y.md", "We delve into the rich tapestry.\n")
    rc, out, _ = run("y.md", "--ignore", "delve", "--json", cwd=tmp_path)
    assert {f["rule"] for f in json.loads(out)["files"][0]["findings"]} == {"rich-tapestry"}


def test_ac18_ignore_phrase_cli(tmp_path):
    write(tmp_path, "y.md", "We delve into the Rich\nTapestry.\n")
    rc, out, _ = run("y.md", "--ignore", "rich tapestry", "--json", cwd=tmp_path)
    assert {f["rule"] for f in json.loads(out)["files"][0]["findings"]} == {"delve"}


# AC 19 -----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text,flagged",
    [
        ("It's not a bug, it's a feature.", True),
        ("It isn't fast, it's instant.", True),
        ("It\u2019s not a bug, it\u2019s a feature.", True),
        ("This is not a bug.", False),
    ],
)
def test_ac19_not_x_but_y(text, flagged):
    assert ("not-x-but-y" in {f.rule for f in core.check_text(text)}) is flagged


# AC 20 -----------------------------------------------------------------------------------
def test_ac20_strict_only(tmp_path):
    write(tmp_path, "s.md", "Fast \u2014 really.\n\nIt is quick, clean, and simple.\n")
    rc, out, _ = run("s.md", "--json", cwd=tmp_path)
    assert rc == 0 and json.loads(out)["total"] == 0
    rc, out, _ = run("s.md", "--json", "--strict", cwd=tmp_path)
    rules = {f["rule"] for f in json.loads(out)["files"][0]["findings"]}
    assert rc == 1 and {"em-dash", "rule-of-three"} <= rules


# AC 21 -----------------------------------------------------------------------------------
def test_ac21_bom_and_invalid_utf8(tmp_path):
    (tmp_path / "bom.md").write_bytes(b"\xef\xbb\xbfdelve\n")
    (tmp_path / "bad.md").write_bytes(b"ok \xff\xfe text\nwe delve\n")
    rc, out, err = run("bom.md", "bad.md", "--json", cwd=tmp_path)
    doc = json.loads(out)
    by = {f["path"]: f["findings"] for f in doc["files"]}
    assert (by["bom.md"][0]["line"], by["bom.md"][0]["col"]) == (1, 1)
    assert (by["bad.md"][0]["line"], by["bad.md"][0]["col"]) == (2, 4)
    assert rc == 1 and "Traceback" not in err


# AC 22 -----------------------------------------------------------------------------------
def test_ac22_cp1252_stdout_in_process(tmp_path, monkeypatch):
    p = write(tmp_path, "arrow.md", "Step \u2192 we delve.\n")
    buf = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(buf, encoding="cp1252"))
    rc = main([str(p)])
    sys.stdout.flush()
    assert rc == 1
    assert b"delve" in buf.getvalue()


def test_ac22_cp1252_pipe_subprocess(tmp_path):
    # Real pipe, no PYTHONIOENCODING: the human line carries the match only, so force a
    # non-cp1252 char into the output via the path name and the JSON-free human output.
    write(tmp_path, "\u2192arrow.md", "We delve \u2192 here.\n")
    env_rc, out, err = run("\u2192arrow.md", cwd=tmp_path)
    assert env_rc == 1, err
    assert "Traceback" not in err and "UnicodeEncodeError" not in err
    assert "delve" in out


# AC 23 -----------------------------------------------------------------------------------
def test_ac23_smoke_on_own_docs():
    rc, out, err = run("SPEC.md", "README.md", "--max", "1000")
    assert rc == 0, err
    assert "Traceback" not in err
