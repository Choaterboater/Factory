PASS

# Tests: `factory ship-audit` and the audit before reshipping (Sentinel, 2026-12-20)

Branch `factory/internal-factory-ship-audit`, compared with `origin/main` (2b3a237; local `main` is stale at 883e206, so every diff here uses `origin/main`).

## Re-check after round 2 (09:0x)

- HEAD is still `e1e512a`, so no app or test code has changed since the pass below. GATES.md (09:04) is now **PASS**: 202 tests, OK (skipped=1).
- I reran it myself with `python -m unittest discover -s tests`: **202 tests, OK (skipped=1)**.
- I reran the mutation (`if reason:` → `if False:` in `daemon.py:236`) against `test_ship_audit*.py`. The same 3 tests fail (50 ran). I restored the file with `git checkout`, and `git status --short -- factory tests` is empty.
- `git status --short -- factory tests skills scripts` is empty, and `git diff --name-only --diff-filter=MDR origin/main -- tests` is empty.

All 20 criteria still PASS, as recorded below.

## Why GATES.md said FAIL, and the fix

The gate run failed on one test, `test_ship_audit_sentinel.test_c17_existing_tests_unchanged`. That test came from the earlier QA pass and ran `git diff --name-only origin/main -- tests`, expecting no output. This only held while the new test files were still uncommitted. Once Patch committed them (FIXES.md), the two **new** files `tests/test_ship_audit.py` and `tests/test_ship_audit_sentinel.py` showed up in the diff. Criterion 17 is about **existing** tests staying unchanged, so the test was wrong, not the app.

Fix (test only, no app code changed): the check now uses `--diff-filter=MDR`, so it only reports edited, deleted or renamed files. I confirmed it still catches a real edit: appending a line to an existing test file made it fail, and restoring the file made it pass. Committed as a separate commit on the branch.

## Build and full suite

`python -m unittest discover -s tests` from the repo root:

```
Ran 202 tests in 80.815s
OK (skipped=1)
```

The skipped test is the existing `test_templates.test_no_enclosing_repo_is_standalone` ("temp dir is inside a git repository on this machine"). It was already skipped before this change and isn't related to it. The new files hold 20 + 30 tests.

Mutation check: I made `reship_waiting` ignore the blocking reason (`if reason:` → `if False:`) so dirty or conflicting builds get reshipped. Three tests failed (`test_sign_in_ships_clean_and_holds_dirty_or_conflicting`, `test_c12_dirty_and_conflict_reason_joined_and_capped`, `test_c13_cleaned_dirty_build_ships_next_time`). I restored `daemon.py` afterwards, and git shows it unchanged.

## Criteria

| # | Result | Evidence |
|---|---|---|
| 1 | PASS | 202 tests (at least 164 required), OK; `tests/test_ship_audit.py` has 20 tests and imports `_home` first |
| 2 | PASS | `test_clean_branch_ahead_and_behind_origin_main`, `test_c2_row_fields_and_counts` |
| 3 | PASS | `test_stale_local_main_counts_behind_against_origin`, `test_base_is_main_without_origin_main`, `test_c3_*` |
| 4 | PASS | `test_same_line_conflict`, `test_modify_delete_conflict`, `test_c4_*` |
| 5 | PASS | `test_missing_branch_is_no_branch_never_conflict`, `test_classify_merge_and_ahead_behind_parsers`, `test_c5_real_merge_tree_bad_ref_is_error` |
| 6 | PASS | `test_dirty_outside_project`, `test_changes_inside_project_workflow_and_never_commit_are_not_dirty`, `test_c6_*` (including a sibling project with a shared prefix, which counts as dirty) |
| 7 | PASS | `test_missing_dir_is_no_worktree`, `test_c7_no_worktree_makes_needs_person` |
| 8 | PASS | `test_same_branch_superseded_and_older_merged_build`, `test_c8_*` |
| 9 | PASS | `test_merged_conflicting_build_is_info_only`, `test_c9_info_rows_never_need_a_person` |
| 10 | PASS | `test_needs_person_when_signed_out_with_waiting_builds`, `test_c10_signed_out` |
| 11 | PASS | `test_cli_exit_codes_text_and_json`, `test_c11_*` |
| 12 | PASS | `test_sign_in_ships_clean_and_holds_dirty_or_conflicting` (exactly one `gh pr create`, for the clean `--head`), `test_c12_*` |
| 13 | PASS | `test_c13_cleaned_dirty_build_ships_next_time` and the rebase case in `test_ship_audit.py` |
| 14 | PASS | `test_reship_audits_unless_forced`, `test_c14_*` (`--force` reaches `git commit`; `retry()` raises `PipelineError`) |
| 15 | PASS | `test_c15_built_membership`; idea and task stay `built`/`done` in the reship tests |
| 16 | PASS | every test that uses the recording exec asserts that no `gh` call was forwarded and no push or fetch happened; `test_c12_with_spec_exec_push_refused_no_pr` |
| 17 | PASS | `test_signed_out_github_leaves_the_build_unshipped_until_reship` and `test_unshipped_builds_ship_when_github_comes_back` both pass; `git diff --diff-filter=MDR origin/main -- tests` is empty; `test_fake_git_that_answers_ok_to_everything_reads_as_clean` |
| 18 | PASS | `test_build_page_shows_needs_rebase` (TestClient), `test_c18_css_rule` (the `.b-needs-rebase` rule doesn't use `--working`) |
| 19 | PASS | `python -m factory --help` lists `ship-audit`; `python -m factory ship --help` lists `--force`; `test_help_lists_ship_audit_and_force`, `test_c19_help_subprocess` |
| 20 | PASS | `git status --short -- factory tests skills scripts` is empty; `git diff --name-only origin/main...HEAD` lists the 9 files (7 in `factory/`, 2 in `tests/`) |

## Live observation (2026-12-20, read-only, not a test)

`FACTORY_HOME=D:/factory python -m factory ship-audit` exited **1**. The sha1 of `factory.db` was `c4030011…` both before and after, so nothing was written. The `--json` output has the keys `auth, base, needs_person, rows`, with `needs_person` set to True.

```
base: origin/main
gh auth: signed out (- The token in default is invalid.)
#19 unshipped factory/internal-factory-ship-root-code ahead=5 behind=0 merge=clean dirty=0 pr=- OK
#18 unshipped factory/internal-mark-ideas-built-not ahead=2 behind=1 merge=clean dirty=0 pr=- OK
#17 unshipped factory/internal-factory-status-light ahead=2 behind=2 merge=clean dirty=0 pr=- same-branch=#4 OK
#16 unshipped factory/internal-spam-filter-into-scanner ahead=3 behind=1 merge=clean dirty=0 pr=- same-branch=#14 OK
#15 unshipped factory/internal-fix-search-words-learn ahead=2 behind=1 merge=clean dirty=0 pr=- OK
#14 unshipped factory/internal-spam-filter-into-scanner ahead=3 behind=1 merge=clean dirty=0 pr=- same-branch=#16 SUPERSEDED by #16
#13 unshipped factory/nes-project-nes-cart-jukebox ahead=1 behind=2 merge=clean dirty=0 pr=- same-branch=#6,#7 OK
#12 unshipped factory/internal-shop-status-panel ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#11 unshipped factory/internal-windows-admin-mcp ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#10 unshipped factory/internal-model-safety-check ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#9 unshipped factory/internal-ha-mqtt-button ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#8 unshipped factory/internal-nes-pad-usb ahead=1 behind=2 merge=clean dirty=0 pr=- OK
#7 pass factory/nes-project-nes-cart-jukebox ahead=1 behind=2 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/29 same-branch=#6,#13 INFO
#5 pass factory/internal-notes-mcp ahead=1 behind=25 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/22 same-branch=#2 INFO
#4 pass factory/internal-factory-status-light ahead=2 behind=2 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/23 same-branch=#17 INFO
#3 pass factory/internal-disk-report ahead=1 behind=25 merge=conflict dirty=0 pr=https://github.com/Choaterboater/Factory/pull/19 INFO
  conflict: projects/internal/disk-report/tests/Acceptance.Tests.ps1
#1 pass factory/internal-shortlinks-api ahead=1 behind=25 merge=clean dirty=0 pr=https://github.com/Choaterboater/Factory/pull/19 INFO
needs a person: yes
```

This matches the spec: 16 is actionable, 14 is superseded by 16, 3's conflict is info only, 13 isn't superseded by the older 7, and the only reason for exit 1 is the gh 401.

## Merge check against related branches (builder step 7)

`git merge-tree --write-tree --name-only <other> HEAD`:
- `origin/main`: clean.
- `factory/internal-factory-ship-root-code` (build 19): clean.
- `factory/internal-mark-ideas-built-not` (build 18): **conflicts in `factory/pipeline.py`**. Whichever of the two merges second needs a manual rebase. This is expected (both edit `reship`), and it doesn't affect this build's criteria.
