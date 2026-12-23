from pathlib import Path

import pytest

from slop_check.markdown import mask_markdown, prepare

FIXTURES = sorted((Path(__file__).parent / "fixtures").iterdir())


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_mask_keeps_length_and_line_breaks(path):
    text = path.read_bytes().decode("utf-8", errors="replace")
    masked = mask_markdown(text)
    assert len(masked) == len(text)
    assert [i for i, c in enumerate(masked) if c == "\n"] == [
        i for i, c in enumerate(text) if c == "\n"
    ]


def test_front_matter_needs_closing_fence():
    assert mask_markdown("---\nkey: delve\n---\nbody").strip() == "body"
    assert "delve" in mask_markdown("---\nkey: delve\nno closer")


def test_toml_front_matter():
    assert "delve" not in mask_markdown("+++\nx = 'delve'\n+++\ntext")


def test_fence_closes_only_on_same_char_and_length():
    text = "````\n```\ndelve\n````\nafter delve"
    masked = mask_markdown(text)
    assert masked.splitlines()[2].strip() == ""
    assert masked.splitlines()[4] == "after delve"


def test_unclosed_fence_runs_to_end():
    assert "leverage" not in mask_markdown("ok\n```\nleverage\nmore leverage")


def test_indented_code_needs_blank_line_before():
    assert "delve" in mask_markdown("para\n    delve continues para")
    assert "delve" not in mask_markdown("para\n\n    delve in code")


def test_indented_line_in_list_is_prose():
    assert "delve" in mask_markdown("- item\n\n    delve continued")


def test_inline_code_matching_backtick_runs():
    masked = mask_markdown("a ``x ` delve`` b `leverage` c")
    assert "delve" not in masked and "leverage" not in masked
    assert masked.startswith("a ") and masked.endswith(" c")


def test_unmatched_backtick_is_literal():
    assert "delve" in mask_markdown("a ` b delve")


def test_link_text_kept_destination_masked():
    masked = mask_markdown("[delve here](https://x.y/leverage)")
    assert "delve here" in masked and "leverage" not in masked


def test_footnote_definition_text_is_kept():
    assert "delve" in mask_markdown("[^1]: we delve here")


def test_directives_inside_code_are_ignored():
    _, ignored = prepare("`<!-- slop-check: off -->`\ndelve")
    assert ignored == set()


def test_directive_lines():
    text = "a\n<!-- slop-check: off -->\nb\n<!--slop-check:on-->\nc <!-- SLOP-CHECK: ignore-line -->"
    _, ignored = prepare(text)
    assert ignored == {2, 3, 4, 5}
