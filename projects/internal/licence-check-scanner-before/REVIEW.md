PASS

# REVIEW: licence check in the scanner (idea #32), re-check

Sentinel, 2026-12-21. Worktree `D:\factory\worktrees\internal-licence-check-scanner-before`.
`origin/main` = `5dad7fb`, branch head = `d9f4bb9` (one commit, 07:53). The code has not changed since that commit.
The only uncommitted files are this folder's `GATES.md` and `TESTS.md`.

## Earlier findings

1. **Code not committed (criterion 16): fixed.** `git status --short -- factory tests skills scripts` is empty.
   `git diff --name-only origin/main...HEAD` lists `factory/{daemon,licence,scanner}.py`, `tests/test_licence.py`,
   `tests/test_licence_acceptance.py`, `tests/test_scanner.py`, `tests/test_idea_research.py`,
   `tests/fixtures/licences/*` and this project folder, which is what criterion 15 allows. The README note is corrected.
2. **A CC0 mention counted as a permissive grant: fixed.** `factory/licence.py:43` now needs `CC0 1.0 Universal`
   followed by waive/dedicate wording. The new `COPYLEFT_TEXT` rule (`licence.py:33`, applied at `:89`) runs after
   block, NC and source-available, and before proprietary and ok. CC BY-SA text gives `ideas-only/copyleft`, and the
   GPL text no longer gets category `proprietary`. `F1CopyleftTextProbe` passes.
3. **The harvest gate missed GitHub URLs: fixed.** `repo_refs()` (`licence.py:123`) scans `github.com/<o>/<r>` first.
   I checked it directly: `blocked_repo()` returns `the-shop/mitnc` for `see https://github.com/the-shop/mitnc`,
   `github.com/the-shop/mitnc.`, the markdown link and `/blob/main/LICENSE` URLs. It returns `None` for
   `the-shop/mitnc-fork` as a token or as a URL, so there is no prefix false positive.
   `test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo` passes.

## Test run

- `python -m unittest discover -s tests -p "test_licence*.py"`: 48 tests, OK.
- `python -m pytest tests -q`: 212 passed, 1 skipped.
- GATES.md (07:54, after the 07:53 commit) is PASS on the full unittest and pytest suites.

## Later

- The text path now gives `review` for full CC BY 4.0 and Zlib texts, because neither has a GRANTS pattern. That is
  safe (a person reads it) but adds noise. Add grant patterns for them.
- A LICENSE file that dual-licenses MIT and GPL gets `ideas-only/copyleft` because COPYLEFT_TEXT runs before the
  grants. That is the conservative direction. Treat "at your option" dual licences as `ok` only if this comes up in
  the registry.
