PASS

# REVIEW: registry-audit release 2, `star-pack` check (Sentinel, 2026-12-26)

Reviewed the working-tree diff on `factory/internal-registry-audit` (head `e17e401`, release 2 not committed yet) against SPEC.md.

## What I checked

- `src/registry_audit/core.py`: `star_packs()` and `format_star_packs()` are added at the end of the file. The diff against
  `e17e401` has no `-` lines (AC 15). I compared the skip rules, the `(first_seen[:10], stars)` key, the `small` rule
  (int/float but not bool, `<= 1`), the integer 80 % rule (`small*5 >= size*4`), the case-folded `owners` count, plain
  `sorted()` on `repos`, the group order `(-size, first_seen, stars)`, the key order of the result, and the `ValueError` for
  `min_group < 2` with features 1–3 line by line. They all match.
- `src/registry_audit/cli.py`: `--min-group` is checked right after `--gap` and before the file is read, and exits 2 with the
  exact message. Text output is `format_text(report)` with the star-pack block printed after it. JSON adds the top-level
  `star_packs` key and leaves `summary`, `groups` and `duplicates` untouched. `audit()` and `format_text()` are not modified.
- Ran it myself: `ruff` is clean and `pytest -q` gives 81 passed. The release-1 test files are byte-identical to `e17e401`.
  The fixture's SHA-256 is `fb4ef170…bd5bd`. On FIX26 line 1 is `17 groups / 61 repos: …` and line 23 is
  `9 star-packs / 102 repos: 8 strong, 1 weak`, followed by the 9 groups in the order AC 4 lists, with 12-09/6 `strong` at
  the boundary.
- I also ran it on today's live `D:/factory/registry.json` (the job's acceptance input), reading only. It gives the same
  `9 star-packs / 102 repos`.
- A run with `PYTHONIOENCODING=cp1252` exits 0, because the output is ASCII.
- Tests: `tests/test_star_packs.py` has one separate `def test_` for each of AC 11a–g, built from made-up dicts. The
  tester's `test_star_packs_order.py` pins the sort tiebreaks.

## Problems

None.

## Note for the ship step

The fixture `tests/fixtures/registry_2026-12-26.json` and the three new test files are **untracked**, and the source changes
are not committed. Ship runs `git add -A <project folder>`, and none of these files is ignored (only `.venv`, the caches,
`research/` and `.factory/pr.json` are). After shipping, check that `git status --short` in this folder is empty, which is
AC 2's "committed" part.

## Later

- `owners` and the groups treat keys that differ only in case (`Foo/bar` and `foo/bar`) as two repos. A registry with both
  would make a group look bigger than it is. That's rare; release 1's duplicate check is where such keys get cleaned up.
- `test_release2_guards.py` skips when commit `e17e401` is missing, as in a shallow CI checkout. That's fine for now. Once
  the branch merges, consider pinning AC 15 against the merge base instead of a hash.
- `size_mb` of `NaN` or a negative number counts as small. Malformed input the spec doesn't mention.
