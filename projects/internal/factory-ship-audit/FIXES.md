# Fixes (Patch, round 1, 2026-12-20)

## REVIEW.md problem 1: the factory code was never committed on the branch (criterion 20)

**Cause:** the builder left the 9 factory files uncommitted in the worktree because it expected the shipper to commit them. The ship step only stages `projects/internal/factory-ship-audit/` and its workflow, so the PR would have held the spec and reports but none of the feature.

**Fix:** committed the 9 files on `factory/internal-factory-ship-audit`. The code is unchanged, as the review said none was needed:
- `factory/shipaudit.py` (new), `factory/cli.py`, `factory/daemon.py`, `factory/github.py`, `factory/pipeline.py`, `factory/web/static/style.css`, `factory/web/templates/build.html`
- `tests/test_ship_audit.py` (new), `tests/test_ship_audit_sentinel.py` (new)

**Checked:**
- `python -m unittest discover -s tests` from the repo root before committing: 202 tests, OK (skipped=1).
- `git status --short -- factory tests skills scripts` is empty after the commit.
- `git diff --name-only origin/main...HEAD` lists exactly those 9 files.
- `git diff --stat` before committing showed small diffs (69+/14-), not whole files rewritten with CRLF.

There is no regression test because this was a packaging problem, not a code bug. The `worktree-dirty-before-ship` check above is the guard.

## TESTS.md / SECURITY.md

Neither file exists. GATES.md is PASS. I made no other changes.

## Round 2: GATES.md FAIL on `test_c17_existing_tests_unchanged`

**Cause:** the gate result is out of date. The gate ran at 08:53. At that point the criterion 17 test still diffed all of `tests/` against `origin/main`, so it flagged the two **new** test files once they were committed. Sentinel fixed the test in `e1e512a` (committed 08:57), and TESTS.md describes the fix: it adds `--diff-filter=MDR` so the check only reports existing tests that were edited, deleted or renamed. It still catches a real edit, which TESTS.md shows by appending a line to an existing test file. So the code needed no change, and I made none in this round.

**Checked (on HEAD `e1e512a`, `origin/main` 2b3a237):**
- `git diff --name-only --diff-filter=MDR origin/main -- tests` prints nothing.
- The gate command `cd ../../.. && python -m unittest discover -s tests`: **202 tests, OK (skipped=1)**. The skipped test is the existing `test_templates` one, which has nothing to do with this change.
- `git status --short -- factory tests skills scripts` is empty, so nothing is left uncommitted outside the project folder.

## Later

I left the items under REVIEW.md's `## Later` alone: re-auditing `needs-rebase` on every check, the manual reship audit for info and superseded rows, the merge with build 18, the faked push in the test exec, and long event text.
