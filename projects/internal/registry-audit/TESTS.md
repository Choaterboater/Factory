PASS

# TESTS: registry-audit release 2, `star-pack` check (Sentinel, 2026-12-26)

Ran on Windows 11 with the project `.venv` (`.venv/Scripts/python.exe`), on branch `factory/internal-registry-audit`,
head `e17e401`. Release 2 is still uncommitted in the working tree (see AC2).

## Build and test

- `python -m ruff check .` → `All checks passed!`
- `python -m compileall -q src` → exit 0
- `python -m pytest -q` → `81 passed in 3.05s` (77 from the gates + 4 added by Sentinel)

## Tests added by Sentinel

- `tests/test_release2_guards.py`: AC1 (the release-1 test files are byte-identical to `e17e401`), AC15 (the `core.py` diff
  only adds lines, and `audit`, `_classify`, `_duplicates`, `_pair` and `format_text` are unchanged). These skip when git
  or commit `e17e401` is missing, for example in a shallow CI checkout.
- `tests/test_star_packs_order.py`: pins the group sort `(-size, first_seen, stars)` on the tie cases. The fixture has no
  two groups with the same size and day, so a planted `-stars` tiebreak got past every builder test (see Mutation runs).

The builder's `tests/test_star_packs.py` already covers AC 2–14 and 11a–g. I read each test against the SPEC and kept them.

## Criteria

| AC | Result | Evidence |
|----|--------|----------|
| 1 ruff / compileall / pytest, release-1 tests unchanged | PASS | all exit 0. `git diff e17e401 -- tests/test_acceptance.py tests/test_core.py tests/test_cli.py` is empty (`test_ac1_release1_tests_unchanged`) |
| 2 fixture hash, 719 keys, committed | PASS (commit part SKIPPED) | sha256 `fb4ef170…bd5bd` and 719 keys (`test_fixture26_hash_and_rows`). **The commit part is SKIPPED:** nothing from release 2 is committed yet, and the fixture is untracked. The build notes say the shipper commits it. I checked rather than trust that: `Pipeline.ship()` passes `paths=[self.rel, …]` (the project folder) to `github.ship`, which runs `git add -A <paths>` and `git commit` *before* the push. `git check-ignore` shows the fixture is not ignored. **The next step must make sure it ends up in the commit.** |
| 3 FIX26 summary 9/102, 8 strong / 1 weak, min_group 5, skipped 0 | PASS | `test_ac3_fix26_summary` |
| 4 group tuples in order, 12-09/6 is strong at the 80 % boundary | PASS | `test_ac4_group_order_and_confidence` and a manual text run |
| 5 the 13 repos at 133★ on 12-26, owners 13, reasons | PASS | `test_ac5_133_group_members` |
| 6 blind spot: 0 of the 13 in 5 s groups, 15 of 102 overall | PASS | `test_ac6_blind_spot_of_5s_check` |
| 7 5 s summary unchanged, first 22 lines == `format_text(audit(reg))` | PASS | `test_ac7_5s_check_unchanged` |
| 8 text line 23 header, 9 lines after it, line 24 and the weak-line prefixes, ASCII | PASS | `test_ac8_text_block` |
| 9 `--min-group` 4/6/2 → 15/126, 6/87, 45/192; FIX25 → 8/89 | PASS | `test_ac9_min_group` (4 cases) |
| 10 `--min-group` 1/0/-3 → exit 2, stderr message, empty stdout; core raises `ValueError` | PASS | `test_ac10_*`. Also checked by hand: the error comes before the file is read (`check nonexist --min-group 1` gives the min-group error, exit 2) |
| 11a 4 of a kind → 0 groups | PASS | `test_unit_four_of_a_kind_not_flagged` |
| 11b 5 large → weak, small 0 | PASS | `test_unit_five_large_repos_weak` |
| 11c same stars on different days → 0 groups | PASS | `test_unit_same_stars_different_days_not_flagged` |
| 11d 4/5 small → strong, 3/5 → weak | PASS | `test_unit_80_percent_boundary` |
| 11e `stars` as `"133"` or `true` skipped; missing `first_seen` skipped; missing `size_mb` counts as not small | PASS | `test_unit_bad_stars_skipped`, `test_unit_missing_first_seen_skipped_and_missing_size_not_small` |
| 11f no `created_at` still joins | PASS | `test_unit_row_without_created_at_still_joins` |
| 11g pure, empty format string | PASS | `test_unit_pure_and_empty_format` |
| 12 sample: zero summary, last line, first line unchanged | PASS | `test_ac12_sample` |
| 13 read-only: SHA and mtime unchanged | PASS | `test_ac13_read_only` |
| 14 `--help` lists `--min-group`; README strings | PASS | `test_ac14_help_and_readme` plus release-1 `test_ac17_readme`. README covers the rule, `--min-group`, `star_packs`, `size_mb` and the 12-09 1★ false positive |
| 15 `core.py` diff adds only; no drive paths or live-registry literal in tests | PASS | `test_ac15_core_diff_adds_only`, `test_ac15_protected_functions_identical`. The literal check is release-1 `test_ac2_test_count_and_no_live_registry`, which scans every `test_*.py`. A manual grep only matches that guard's own needle strings |

## Mutation runs (temp copy, `PYTHONPATH=<copy>/src`)

| planted bug | result |
|---|---|
| `small*5 > size*4` (80 % boundary) | killed |
| `bool` stars accepted | killed |
| `size_mb < 1` instead of `<= 1` | killed |
| `size <= min_group` (off by one) | killed |
| owners counted case-sensitively | killed |
| `first_seen` length check loosened to 7 | killed |
| CLI `--min-group` validation removed | killed |
| sort tiebreak `-stars` | **survived** the builder's tests; **killed** by the new `test_star_packs_order.py` |

## Notes for the next step

- Commit the project folder, including `tests/fixtures/registry_2026-12-26.json`, `tests/test_star_packs.py`,
  `tests/test_star_packs_order.py`, `tests/test_release2_guards.py`, `RESEARCH.md` and `SPEC.md`. After the commit,
  `git status --short tests/fixtures/registry_2026-12-26.json` must print nothing (AC2).
- Shipping is still blocked by the `gh` 401 error. The user needs to run `gh auth login`.
- Don't put a forbidden needle string (a drive path or the live-registry filename followed by a quote) in a test file,
  even in a comment. Release-1's guard scans every test file except its own.
