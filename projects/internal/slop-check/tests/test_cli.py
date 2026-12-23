import io
import json
import sys
from pathlib import Path

import pytest

from slop_check import __version__
from slop_check.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).parents[1]


@pytest.fixture
def three(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("We delve here.\n\nWe leverage that.\n\nIn conclusion, done.\n", encoding="utf-8")
    return p


def test_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"slop-check {__version__}" == "slop-check 0.1.0"


def test_help_lists_options(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    for opt in ("--json", "--max", "--ignore", "--strict", "--list-rules"):
        assert opt in out


def test_no_paths_is_usage_error(capsys):
    assert main([]) == 2
    assert "PATH" in capsys.readouterr().err


def test_list_rules(capsys):
    assert main(["--list-rules"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert 60 <= len(lines) <= 100
    assert any(line.startswith("em-dash ") and " off " in line for line in lines)


def test_list_rules_json(capsys):
    assert main(["--list-rules", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {"id", "category", "default_on", "suggestion"} == set(rows[0])


def test_human_output(tmp_path, capsys):
    p = tmp_path / "s.md"
    p.write_text("a\nb\nWe will delve into the rich tapestry of options.\n", encoding="utf-8")
    assert main([str(p)]) == 1
    out = capsys.readouterr().out.splitlines()
    name = p.as_posix()
    assert out[0] == f"{name}:3:9: delve: delve (explore, look at, or just start)"
    assert out[1].startswith(f"{name}:3:24: rich-tapestry: rich tapestry (")
    assert out[-1] == "2 finding(s) in 1 file(s); max 0: FAIL"


def test_max_budget_exit_codes(three, capsys):
    assert main([str(three)]) == 1
    assert main([str(three), "--max", "3"]) == 0
    assert main([str(three), "--max", "2"]) == 1
    capsys.readouterr()
    assert main([str(three), "--max", "-1"]) == 2
    assert "--max" in capsys.readouterr().err


def test_json_output(three, capsys):
    assert main([str(three), "--json"]) == 1
    captured = capsys.readouterr()
    doc = json.loads(captured.out)
    assert captured.err == ""
    assert set(doc) == {"files", "total", "max", "ok"}
    assert (doc["total"], doc["max"], doc["ok"]) == (3, 0, False)
    [entry] = doc["files"]
    assert entry["path"] == three.as_posix()
    for f in entry["findings"]:
        assert set(f) == {"line", "col", "rule", "category", "match", "suggestion"}
    assert entry["findings"][0] == {
        "line": 1,
        "col": 4,
        "rule": "delve",
        "category": "inflated-vocabulary",
        "match": "delve",
        "suggestion": "explore, look at, or just start",
    }


def test_json_lists_clean_files(tmp_path, capsys):
    p = tmp_path / "clean.md"
    p.write_text("Plain words only.\n", encoding="utf-8")
    assert main([str(p), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["files"] == [{"path": p.as_posix(), "findings": []}] and doc["ok"] is True


def test_missing_path_still_reports_others(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("good.md").write_text("fine text\n", encoding="utf-8")
    assert main(["nope.md", "good.md"]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: nope.md: ")
    assert "0 finding(s) in 1 file(s)" in captured.out


def test_directory_output_order(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("docs/sub").mkdir(parents=True)
    Path("docs/.hidden").mkdir()
    Path("docs/z.md").write_text("delve", encoding="utf-8")
    Path("docs/sub/b.MARKDOWN").write_text("delve", encoding="utf-8")
    Path("docs/.hidden/c.md").write_text("delve", encoding="utf-8")
    Path("docs/notes.txt").write_text("delve", encoding="utf-8")
    assert main(["docs", "--max", "5"]) == 0
    paths = [line.split(":")[0] for line in capsys.readouterr().out.splitlines()[:-1]]
    assert paths == ["docs/sub/b.MARKDOWN", "docs/z.md"]


def test_stdin(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("we delve\n"))
    assert main(["-"]) == 1
    assert capsys.readouterr().out.startswith("<stdin>:1:4: delve: delve")


def test_ignore_flag(three, capsys):
    assert main([str(three), "--ignore", "delve", "--ignore", "In Conclusion", "--max", "1"]) == 0
    out = capsys.readouterr().out
    assert "leverage" in out and "delve" not in out and "in-conclusion" not in out


def test_strict_flag(tmp_path, capsys):
    p = tmp_path / "d.md"
    p.write_text("Fast, cheap, and reliable \u2014 pick two.\n", encoding="utf-8")
    assert main([str(p)]) == 0
    assert main([str(p), "--strict"]) == 1
    assert "em-dash" in capsys.readouterr().out


def test_code_fixture_exits_zero(capsys):
    assert main([str(FIXTURES / "all_in_code.md")]) == 0
    assert capsys.readouterr().out.strip().endswith("0 finding(s) in 1 file(s); max 0: OK")


def test_cp1252_stdout_does_not_crash(tmp_path, monkeypatch):
    p = tmp_path / "arrow\u2192.md"  # the arrow is printed as part of the path
    p.write_text("We delve \u2192 there.\n", encoding="utf-8")
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    assert main([str(p)]) == 1
    out.flush()
    assert b"delve" in raw.getvalue()


def test_smoke_on_own_docs(monkeypatch, capsys):
    monkeypatch.chdir(PROJECT)
    assert main(["SPEC.md", "README.md", "--max", "1000"]) == 0
