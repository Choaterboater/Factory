import re
from pathlib import Path

from slop_check.core import check_paths, check_text, expand_paths
from slop_check.rules import CATEGORIES, RULES, active_rules

FIXTURES = Path(__file__).parent / "fixtures"
SENTENCE = "We will delve into the rich tapestry of options."


def rules_of(text, **kw):
    return [f.rule for f in check_text(text, **kw)]


def test_rule_table_is_well_formed():
    assert 60 <= len(RULES) <= 100
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    for r in RULES:
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", r.id), r.id
        assert r.category in CATEGORIES
        assert r.suggestion.strip()
    off = {r.id for r in RULES if not r.default_on}
    assert off == {"em-dash", "rule-of-three"}
    assert {r.category for r in RULES} == set(CATEGORIES)


def test_rules_file_has_provenance_comment():
    head = (Path(__file__).parents[1] / "src/slop_check/rules.py").read_text(encoding="utf-8")
    first = head.splitlines()[0]
    assert first.startswith("# Provenance") and "original" in first
    assert "slopsans" in head[:600] and "no licence" in head[:600]


def test_delve_and_rich_tapestry_positions():
    findings = check_text(f"title\n\n{SENTENCE}\n")
    got = {(f.rule, f.line, f.col) for f in findings}
    assert ("delve", 3, SENTENCE.find("delve") + 1) in got
    assert ("rich-tapestry", 3, SENTENCE.find("rich") + 1) in got
    assert (3, 9) == (findings[0].line, findings[0].col)


def test_case_insensitive_whole_words():
    assert "delve" in rules_of("DELVE now")
    assert rules_of("the delvery of a tapestryish rug") == []


def test_phrase_across_line_break():
    [f] = check_text("a rich\ntapestry")
    assert (f.rule, f.line, f.col, f.match) == ("rich-tapestry", 1, 3, "rich tapestry")


def test_columns_count_characters_not_bytes():
    [f] = check_text("héllo wörld delve")
    assert f.col == 13


def test_findings_sorted_and_overlaps_kept():
    assert rules_of("Let's delve into it.") == ["lets-dive-in", "delve"]
    f = check_text("b delve\na leverage")
    assert [(x.line, x.col) for x in f] == sorted((x.line, x.col) for x in f)


def test_flagged_in_heading_link_text_and_list_item():
    findings = check_text((FIXTURES / "prose.md").read_text(encoding="utf-8"))
    lines = {f.line for f in findings}
    assert {1, 3, 4} <= lines  # heading, list item, link text


def test_all_in_code_fixture_is_clean():
    text = (FIXTURES / "all_in_code.md").read_text(encoding="utf-8")
    assert check_text(text, active_rules(strict=False)) == []


def test_crlf_file_columns():
    text = (FIXTURES / "crlf.md").read_bytes().decode("utf-8")
    assert [(f.rule, f.line, f.col) for f in check_text(text)] == [("delve", 2, 4)]


def test_not_x_but_y():
    assert "not-x-but-y" in rules_of("It's not a bug, it's a feature.")
    assert "not-x-but-y" in rules_of("It isn't fast, it's instant.")
    assert "not-x-but-y" in rules_of("This is not just a tool, but a platform.")
    assert rules_of("This is not a bug.") == []


def test_strict_only_rules():
    text = "Fast, cheap, and reliable \u2014 pick two."
    assert rules_of(text) == []
    strict = rules_of(text, rules=active_rules(strict=True))
    assert "em-dash" in strict and "rule-of-three" in strict


def test_ignore_by_rule_id_and_phrase():
    assert "delve" not in rules_of(SENTENCE, ignore=["delve"])
    assert "rich-tapestry" not in rules_of(SENTENCE, ignore=["Rich  Tapestry"])
    assert "rich-tapestry" in rules_of(SENTENCE, ignore=["delve"])


def test_ignore_line_directive_same_line_only():
    text = "delve <!-- slop-check: ignore-line -->\ndelve"
    assert [f.line for f in check_text(text)] == [2]


def test_ignore_next_line_directive():
    text = "<!-- slop-check: ignore-next-line -->\ndelve\ndelve"
    assert [f.line for f in check_text(text)] == [3]


def test_off_on_region():
    text = "delve\n<!-- slop-check: off -->\ndelve\nleverage\n<!-- slop-check: on -->\ndelve"
    assert [f.line for f in check_text(text)] == [1, 6]


def test_bom_is_stripped(tmp_path):
    p = tmp_path / "bom.md"
    p.write_bytes("\ufeffdelve\n".encode())
    [(name, [f])] = check_paths([str(p)])[0]
    assert (f.line, f.col) == (1, 1)


def test_invalid_utf8_does_not_crash(tmp_path):
    p = tmp_path / "bad.md"
    p.write_bytes(b"ok \xff\xfe delve \x80\n")
    results, errors = check_paths([str(p)])
    assert errors == [] and [f.rule for f in results[0][1]] == ["delve"]


def test_directory_expansion(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "node_modules").mkdir()
    for rel in ("a.md", "sub/b.MARKDOWN", "notes.txt", ".hidden/c.md", "node_modules/d.md"):
        (tmp_path / rel).write_text("delve", encoding="utf-8")
    files, errors = expand_paths([str(tmp_path)])
    base = tmp_path.as_posix()
    assert files == [f"{base}/a.md", f"{base}/sub/b.MARKDOWN"]
    assert errors == []
    assert expand_paths([str(tmp_path)]) == (files, errors)


def test_explicit_file_checked_whatever_extension(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("delve", encoding="utf-8")
    results, _ = check_paths([str(p)])
    assert results[0][1][0].rule == "delve"
