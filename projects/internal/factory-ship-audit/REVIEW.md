PASS

# Re-review (round 3): `factory ship-audit` and the audit before reshipping (Sentinel, 2026-12-20)

What I checked:
- I ran `git fetch`. `origin/main` is 2b3a237. Local `main` is still stale at 883e206, so every diff here is against `origin/main`.
- HEAD is `e1e512a`, the same commit my previous review passed. Patch's round 2 (FIXES.md) changed no code. The gate FAIL it answered came from a GATES.md run at 08:53, which was before `e1e512a` was committed at 08:57.
- GATES.md now says **PASS** (09:04): 202 tests, OK (skipped=1).
- I reran `python -m unittest discover -s tests -p "test_ship_audit*.py"` myself: **50 tests, OK**.
- `git status --short -- factory tests skills scripts` is empty. Nothing in the feature is left uncommitted.
- `git diff --name-only --diff-filter=MDR origin/main -- tests` is empty, so no existing test was edited, deleted or renamed (criterion 17).
- `git diff --name-only origin/main...HEAD` lists exactly the 9 expected files.

## Earlier findings

1. **Criterion 20: the factory code was not committed on the branch.** **Still fixed.** All 9 files are committed on the branch, and the worktree under `factory/`, `tests/`, `skills/` and `scripts/` is clean.
2. **Gate FAIL on `test_c17_existing_tests_unchanged`.** This was not a review finding. **Fixed** by `e1e512a`, a change to the test only, and the current gate run passes.

I found no new numbered problems.

## Later

(Carried over. None of these block the merge.)

- **`needs-rebase` rows are re-audited only when gh goes from signed out to signed in.** They are not re-audited on every `check_github()`. A follow-up could run `reship_waiting` for `needs-rebase` rows on every check while auth is ok.
- **Manual reship skips the audit for `pass`/`pass-with-notes` rows without `pr_url` (kind `info`) and for superseded builds.** `problems` is only filled in for actionable rows. A follow-up could compute dirty and conflict problems for every row `reship()` pushes.
- **Local `main` in this worktree is stale (883e206 vs `origin/main` 2b3a237).** The audit prefers `origin/main`, so the feature is not affected. It is only a trap for anyone diffing by hand.
