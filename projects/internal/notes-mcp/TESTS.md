PASS

# TESTS: notes-mcp (Sentinel, 2026-12-18, round 7)

Checked against SPEC.md (acceptance criteria 1-19, plus F2/F4). I did not change any app code.

Patch's round-5 fix (`src/notes_mcp/notes.py` modified 19:14, after the round-6 report) closes the alias
regression. `iter_notes` now never enters a child folder whose real path is not `realpath(parent)/name`. Patch
used this instead of my suggested abspath one-liner, and was right to: the one-liner drops nested folders when
the walk starts from an alias. This round adds `tests/test_fixes_round5_sentinel.py` (10 tests) to check the
fix beyond the two original regression tests.

## Build and test runs (Windows 11, project `.venv`, Python 3.14; symlinks and junctions both permitted, 0 skips)

- `python -m pip install -e ".[dev]"` -> exit 0
- `python -m ruff check .` -> `All checks passed!`; `python -m compileall -q src` -> exit 0
- `python -m pytest -q -W error::SyntaxWarning` -> **135 passed** (125 existing tests + 10 new)
- `grep -rn "print(" src` -> no matches

## New tests (`tests/test_fixes_round5_sentinel.py`)

Each walk runs in a subprocess with a timeout, so a loop fails the test instead of hanging the run.

- Listing through an alias subfolder (`aaa -> sub`), as both a symlink and a junction, keeps the nested folders.
- NOTES_DIR given through a symlink or a junction to the notes folder.
- NOTES_DIR given in upper case, in lower case, and as an 8.3 short name.
- Nested aliases: an alias that sorts after its target, an alias at depth 1, and a loop back to the root from
  depth 2.
- An alias to a hidden folder (`pub -> .private`) is not listed and not searched.
- Seeded random layouts (150 trees): real folders, some of them hidden, plus symlinks and junctions pointing at
  random real folders (ancestors, the root, hidden folders). Invariant: the listing and the search hits are
  exactly the non-hidden real notes, each once, under their real path.

**Check that the tests can fail.** I ran them against a temp copy of the package with the `is_alias` check
removed (the round-4 code, loaded via `PYTHONPATH`; `notes_mcp.__file__` confirmed the copy). Result: 6 failed,
including the random-layout test and both original alias tests. With the real code, all of them pass.

## Criteria

| # | Criterion | Result | Evidence |
|---|-----------|--------|----------|
| 1 | Install; ruff + compileall exit 0 | PASS | runs above |
| 2 | pytest exits 0; a direct test and a `Client` test for each tool | PASS | 135 passed; `test_server.py` |
| 3 | `list_tools()` returns exactly the 3 tools, each with a description | PASS | `test_ac3_exact_tools_with_descriptions` |
| 4 | `list_notes` returns count 2 in order; ignored files absent | PASS, including loops, aliases and random alias layouts | `test_ac4_ac5_listing`, loop/alias tests, `test_random_alias_layouts_match_real_notes` |
| 5 | Titles, integer size, ISO `modified` | PASS | `test_ac4_ac5_listing`, mtime tests |
| 6 | `subfolder="sub"` / `".."` | PASS, including a subfolder that is an alias | `test_ac6_subfolder`, `test_listing_through_alias_subfolder_*` |
| 7 | `read_note("a.md")` returns exact content and title | PASS | `test_ac7_read_exact` |
| 8 | Read errors return clearly; server keeps answering | PASS | `test_ac8_read_errors_and_server_survives` |
| 9 | A symlink or junction escaping the root is refused and not listed | PASS | `test_ac9_symlink_escape`, `test_ac9_junction_escape` |
| 10 | `search_notes("apple")` scores, order, line numbers | PASS, including alias layouts | `test_ac10_search_apple`, alias tests |
| 11 | Case handling | PASS | `test_ac11_case` |
| 12 | AND semantics | PASS | `test_ac12_and` |
| 13 | No regex; a blank query is an error | PASS | `test_ac13_no_regex_and_blank` |
| 14 | `max_results` bounds | PASS | `test_ac14_max_results` |
| 15 | `NOTES_DIR` unset or missing gives errors that name it | PASS | `test_ac15_notes_dir_errors` |
| 16 | `note://` resource | PASS | `test_ac16_resource` |
| 17 | Invalid UTF-8 | PASS | `test_ac17_invalid_utf8` |
| 18 | Closed stdin writes nothing to stdout; no `print(` | PASS | `test_ac18_*`, grep |
| 19 | README content; CI green on the PR | README: PASS (`test_ac19_readme`). CI: **SKIPPED** | `gh auth status`: "Failed to log in to github.com account". The workflow file and the project are still untracked, and there is no PR |

## Earlier findings: status

- Junction loops: **fixed** (both loop tests pass, and the random layouts include loops).
- Unicode-whitespace strip: **fixed.**
- An alias hiding its target (round 6): **fixed.**

## Non-blocking (not a regression; this behaviour predates round 5)

- An explicit path through an alias to a hidden folder still works. With `pub -> .private`, both
  `read_note("pub/s.md")` and `list_notes(subfolder="pub")` return the hidden note. The listing and search
  without a subfolder do not show it. The target is inside NOTES_DIR and the user created the link, so this
  does not fail F1/AC9. If we want to close it, `resolve_note`/`resolve_folder` could also reject a path whose
  *resolved* path has a hidden component relative to the root.
- AC 19 still needs a PR with a green CI run. A `windows-latest` job would let the junction tests run in CI.
