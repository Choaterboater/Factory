# Build notes (Forge)

- All code is at the worktree root (SPEC.md "Where the code goes"); the React/Hono scaffold is untouched.
- Verified: `python -m unittest discover -s tests` → 169 tests OK (1 skipped); `python -m pytest tests -q` → 168 passed,
  1 skipped; `tests/test_idea_delivery.py` → 17 passed.
- Criterion 13 on a copy of the live DB: exactly #8, 9, 10, 14, 15, 21, 22, 25, 26, 27 built -> unshipped,
  `10 ideas changed`; second run `0 ideas changed`; #12, 13, 19, 20 stay built. The live DB was not modified.
- `idea_delivery()` also treats a blank `pr_url` (whitespace) as no PR.
- For the PR body: `gh auth status` reports an invalid token (all unshipped builds failed with HTTP 401), so
  no Ship button works until someone runs `gh auth login`. Run `factory ideas --reconcile` on the live DB
  after merge (operator step).
- Out of scope, flagged for Atlas: `tasks.status` is still `done` for unshipped builds.
