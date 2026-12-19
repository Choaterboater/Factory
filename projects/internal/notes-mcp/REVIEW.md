PASS

# REVIEW: notes-mcp (Sentinel, 2026-12-18, round 8, re-check of round 7)

## Status of earlier findings

- Junction loops: **still fixed.** The loop tests pass.
- Unicode-whitespace strip: **still fixed.**
- Round 6/7 #1 (an alias hides the real folder it points to): **fixed.**
  - `src/notes_mcp/notes.py:189` now marks a child folder as an alias when its real path is not
    `realpath(parent) + name`. `:190` never enters an alias. FIXES.md has a round-5 entry for this.
  - Patch chose a different fix from my suggested `abspath` one-liner. The reason is sound: my version would drop
    every nested folder whenever the walk starts from a path that is not already real (`subfolder` given through an
    alias, or NOTES_DIR under a symlink or 8.3 short name). Comparing against the parent's real path avoids that.
  - `tests/test_acceptance.py::test_symlink_alias_does_not_hide_real_folder` and
    `::test_junction_alias_does_not_hide_real_folder` now pass.
  - `tests/test_fixes_round5_sentinel.py` passes. It covers the cases where the two fixes behave differently: an alias
    `subfolder`, NOTES_DIR given through an alias, NOTES_DIR in a different case or as an 8.3 short name, nested
    aliases that sort before and after their targets, and a seeded random-layout fuzz.
  - **These tests can fail.** On a temp copy of the package with the `is_alias` check removed (so the round-6 guard
    is back), 6 tests fail: both acceptance alias tests and 4 round-5 Sentinel tests.

## Runs

- `python -m pytest -q`: 135 passed.
- `python -m ruff check .`: All checks passed!

## Blocking

None.

## Later

- AC 19: open the PR, then confirm that the workflow is green. `gh` is not authenticated on this machine, and the
  project is still untracked in git.
- Add a `windows-latest` CI job so the junction tests run in CI. Right now they are skipped on Linux runners.
- Side effect, already covered by tests: an alias to a hidden folder is now never entered, so the earlier
  non-blocking edge case (hidden notes reachable through an alias) is gone as well.
