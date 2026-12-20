PASS

# TESTS: shipping commits the factory code a build changed

Sentinel, 2026-12-20. Checked against SPEC.md, run from the worktree root
`D:\factory\worktrees\internal-factory-ship-root-code` (branch `factory/internal-factory-ship-root-code`).

## Build and gates

| Gate | Result |
|---|---|
| `pwsh -NoProfile -File build.ps1` (Install + Build + Test, project folder) | PASS: parsed 5 files, PSScriptAnalyzer clean, Pester 9/9 |
| `python -m unittest discover -s tests` (repo root, CI's command) | PASS: **Ran 179 tests, OK (skipped=1)** |
| `python -m unittest tests.test_ship_paths -v` | PASS: 15/15 (builder) |
| `python -m unittest tests.test_ship_paths_qa -v` | PASS: 12/12 (Sentinel, new) |

## New tests (Sentinel)

`tests/test_ship_paths_qa.py`, committed on this branch as `0985b5d`. I wrote them from SPEC.md, independently of
the builder's tests. They use real git in a temp repo and a fake exec for `git push` and `gh`. They add:
- a fresh ship that also checks the workflow file and the PR URL,
- a deleted tracked file in `skills/`,
- a project-level `registry.json` (it must still be committed, because only the root files are excluded),
- `paths=None`,
- the guard's cap of 20 names,
- the guard running before the "shipping disabled" check,
- no guard when `paths=[]`,
- a sibling folder `projects/internal/thing-old` (it must be flagged),
- the real-world reship, where local `main` is stale and `origin/main` has moved on through daily scans,
- `reship()` storing the guard error as `unshipped`, and `reship()` succeeding on a `scripts/` change.

**Planted bugs** (each one applied to `factory/github.py`, both test files run, then the file restored byte-for-byte;
`git status -- factory` is clean afterwards): 11 of 11 caught.
no initial `git reset`, no runtime-file unstage, no merge-base revert, base resolved from local `main` only, guard
removed, guard counting NEVER_COMMIT files, guard skipped, `build_paths` ignoring untracked files, no shared
dirs, no 20-name cap, and `_under` matching by prefix. Two of them survived the first round: the local-base-only one
and the `_under` one. I tightened `test_reship_against_origin_main_when_local_main_is_stale` and added
`test_guard_flags_sibling_project_with_shared_prefix`, and both are now caught.

## Acceptance criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | `14f934a` (or a merge of the fix branch) in `main..HEAD` | PASS | `14f934a` and merge `a1cfc2b` are both present |
| 2 | Full suite ≥ 163 tests, 0 failures/errors | PASS | 179 tests, OK (skipped=1). 152 + 6 fix branch + 9 builder + 12 QA |
| 3 | `tests.test_ship_paths -v` has a passing test per criterion 4-10 | PASS | `test_c04` … `test_c11` all ok |
| 4 | Root-file change, fresh ship | PASS | `test_c04_*`; QA `test_fresh_ship_commits_root_files_and_opens_pr` (commit is exactly the 4 expected files, PR URL set) |
| 5 | No factory change: exactly project + workflow | PASS | `test_c05_*`; QA `test_build_paths_project_only_without_workflow` |
| 6 | Runtime files never committed (paths non-empty and `[]`) | PASS | `test_c06_*`; QA `test_paths_none_*`, `test_project_level_registry_json_is_committed` |
| 7 | Pre-staged file outside paths: not committed, error, no push/gh | PASS | `test_c07_*` (planted bug "no reset" is caught only here) |
| 8 | Dirty-tree guard on unstaged change | PASS | `test_c08_*`; QA cap-at-20, sibling-prefix and guard-before-disabled tests |
| 9 | Reship removes runtime noise from `main...HEAD` | PASS | `test_c09_*`, `test_runtime_file_added_by_branch_*`; QA stale-local-main and origin/main test |
| 10 | `reship()` end to end | PASS | `test_c10_*`; QA `test_reship_succeeds_after_leftover_is_cleaned`, `test_reship_with_leftover_stays_unshipped_with_guard_error` |
| 11 | Untracked root files don't block and aren't committed | PASS | `test_c11_*`, `test_untracked_files_and_bookkeeping_alone_do_not_block` |
| 12 | Scaffold unchanged; `build.ps1 -Task Test` passes | PASS | The diff command prints nothing. `src/`, `scripts/` and `tests/` are untracked, so I compared them to `templates/scripts-powershell`: `tests/` is identical, and `src/` and `scripts/` differ only in the filled-in `{{project_title}}`/`{{customer}}`/`{{description}}` placeholders. Pester 9/9 |
| 13 | `git status --short -- factory tests skills scripts` empty | PASS | empty (after committing `tests/test_ship_paths_qa.py`) |
| 14 | `main...HEAD` lists no `registry.json`/`CATALOG.md` | PASS (see note) | Against `origin/main`, the PR base: `factory/github.py`, `factory/pipeline.py`, `tests/test_ship_paths.py`, `tests/test_ship_paths_qa.py` |
| post | Reship builds 15, 16, 18 and check `gh pr diff` includes `factory/*.py` | SKIPPED | Needs `gh auth login` after merge. SPEC marks this out of scope for this build |

### Note on criterion 14

Run literally, `git diff --name-only main...HEAD` also lists `CATALOG.md` and `registry.json`. The reason is that
the local `main` ref in this checkout is stale: it is at `883e206`, while `origin/main` is at `2b3a237`, two
`factory: daily scan` commits ahead (`git log main..origin/main`). Those two commits are already on `origin/main`,
and the branch doesn't change either file itself. `git diff --name-only origin/main...HEAD`, the diff the PR will
show, lists neither file. The QA test `test_reship_against_origin_main_when_local_main_is_stale` reproduces this
exact shape and checks that `ship()` resolves `origin/<base>` first.

## Observations (non-blocking)

- Feature 2 says to stage with `":(exclude)registry.json" ":(exclude)CATALOG.md"` pathspecs. Instead, the builder
  unstages each NEVER_COMMIT file with `git reset -q -- <f>` after `git add`, and leaves a comment saying the exclude
  form skips some untracked dirs on git 2.55. The behaviour the criteria check is the same, and criterion 6 and the
  planted bugs confirm it.
- `_revert_runtime_files` uses `git checkout <mb> -- <f>`, which also overwrites the worktree copy. SPEC says this is
  safe because the live files are read from the main checkout (`config.home()`).
- This build's own ship runs through the daemon's current (old) `ship()`. The root files are already committed on
  the branch, so they will be in the PR.

## For the next step (review / merge)

- Review the PR diff against `origin/main`. It should list exactly the 4 files above.
- After merging and running `gh auth login`: reship 15, 16 and 18, then run `gh pr diff <url> --name-only` for each.
  Each must include its `factory/*.py` files and list neither `registry.json` nor `CATALOG.md`.
