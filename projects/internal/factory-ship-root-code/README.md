# factory-ship-root-code

Shipping now commits the factory code a build actually changed, never commits the runtime files
`registry.json` / `CATALOG.md`, and refuses to push when tracked changes would be left behind.

**The change is in Python at the repo root, not in this folder.** The PowerShell scaffold here is unchanged and
only exists so the factory's gates (`.factory/project.json`) still run.

| File (repo root) | What changed |
|---|---|
| `factory/github.py` | `SHARED_DIRS`, `NEVER_COMMIT`, `changed()`, `build_paths()`; `ship()` clears the index, stages only `paths` (or `.`), unstages the runtime files, reverts runtime-file noise already on the branch (`_revert_runtime_files`, merge-base with `origin/<base>` or `<base>`), and has a dirty-tree guard |
| `factory/pipeline.py` | `Job.ship()` and `reship()` pass `github.build_paths(...)` as `paths` |
| `tests/test_ship_paths.py` | 15 tests (builder): real git in a temp repo, fake `exec` for `git push` / `gh` |
| `tests/test_ship_paths_qa.py` | 12 tests (Sentinel, written separately from SPEC.md): stale local `main`, sibling-prefix folders, 20-name cap, guard before "disabled", `reship()` end to end |

Key lines: `SHARED_DIRS` / `NEVER_COMMIT` at `factory/github.py:86-88`, `changed()` `:91`, `build_paths()` `:107`,
`_revert_runtime_files()` `:119`, `ship()` `:136` (guard error `:154`); `build_paths` is called from
`factory/pipeline.py:488` (`Job.ship`) and `:631` (`reship`).

## Behaviour

- `build_paths(cwd, rel, workflow)` = the project folder and its workflow (when they exist) + each of `factory`,
  `tests`, `skills`, `scripts` that has tracked changes or untracked, not-ignored files.
- The ship commit never contains `registry.json` or `CATALOG.md`. If an earlier commit on the branch changed
  them, the ship commit puts back the merge-base version, so `git diff main...HEAD` no longer lists them.
- Guard: after the commit, if a tracked file outside `paths` (other than the runtime files) still differs from
  `HEAD`, `ship()` returns `error: "uncommitted changes outside the project: <files>"` and runs no `git push` and
  no `gh`. `reship()` stores that as `builds.error` with status `unshipped`. Untracked files never block.
- Staging uses `git add -A -- <paths>` and then `git reset -q -- <file>` for each runtime file. `:(exclude)`
  pathspecs are deliberately not used: git 2.55.0.windows.2 then silently skips untracked dirs such as
  `projects/internal/thing`.

## Install / run

There is nothing to install. The change runs whenever the factory ships a build. To ship a build by hand:
`python -m factory ship <build-id>` (from the repo root; needs `gh auth login`).

## Test

From the repo root (`D:\factory\worktrees\internal-factory-ship-root-code`), with Python 3.14 (stdlib `unittest`
only):

```powershell
python -m unittest tests.test_ship_paths tests.test_ship_paths_qa -v   # this change: 27 tests
python -m unittest discover -s tests                                    # whole factory suite
```

Herald re-ran these on 2026-12-20: **27/27 OK**, and the full suite **Ran 179 tests, OK (skipped=1)**. The one skip
is `test_templates.ScaffoldTests.test_no_enclosing_repo_is_standalone`, which skips itself when the temp dir is
inside a git repo on this machine. It isn't related to this change. (The builder's earlier figure of 167 came from
before Sentinel's 12 QA tests were added.)

Scaffold gates, from this folder (unchanged; re-run 2026-12-20: Build clean, Pester 9/9):

```powershell
pwsh -NoProfile -File build.ps1 -Task Install
pwsh -NoProfile -File build.ps1 -Task Build
pwsh -NoProfile -File build.ps1 -Task Test
```

## What testing and review found

- **TESTS.md (Sentinel): PASS.** All 14 SPEC criteria pass. Sentinel planted 11 bugs in `factory/github.py` and
  both test files caught all 11. Two of them (local-only base resolution, and prefix matching in `_under`) got past
  the first round, so Sentinel tightened the tests. Criterion 14 was checked against `origin/main`; see the stale
  `main` note below.
- **REVIEW.md: PASS, no problems.** Known limits ("Later"):
  - `changed()` (`factory/github.py:91-105`) ignores a failed `git diff`. If git fails there, the guard sees
    "nothing left" and the push goes ahead.
  - When the guard fires, the ship commit has already been made locally. Each reship adds another commit, so the
    branch can collect several ship commits. This is harmless.
  - `_revert_runtime_files` uses `git checkout <mb> -- <f>`, which also overwrites the worktree copy. That's safe
    because the live `registry.json`/`CATALOG.md` are read from `config.home()`. Re-check this if the scanner ever
    reads them from the worktree.
  - SPEC asked for `:(exclude)` pathspecs. The code uses add-then-`git reset` instead (git 2.55 quirk, see above),
    and the result is the same.
  - Worth filing: untrack `registry.json`/`CATALOG.md` on `main` (`git rm --cached` + `.gitignore`).

## After merge (needs `gh auth login`)

Reship builds 15, 16 and 18 (`python -m factory ship 15`, then 16 and 18), then for each PR:
`gh pr diff <url> --name-only` must include `factory/*.py` and must not list `registry.json` or `CATALOG.md`.
Check first that the other unshipped worktrees are clean under `factory tests skills scripts`. The guard now
refuses to push them otherwise.

## Notes for the next step (2026-12-20)

- The root files are already committed on this branch (`ad3a8fa`, on top of the merge of
  `origin/fix/ship-factory-paths`). Only this project folder and its workflow file are left for the shipper.
- `git diff --name-only origin/main...HEAD` = `factory/github.py`, `factory/pipeline.py`, `tests/test_ship_paths.py`,
  `tests/test_ship_paths_qa.py` (re-checked by Herald, 2026-12-20; `git status -- factory tests skills scripts` empty).
  Local `main` in `D:\factory` is 2 "daily scan" commits behind `origin/main` (883e206 vs 2b3a237), so
  `main...HEAD` also lists `registry.json` / `CATALOG.md`. That's a stale local ref, not branch content. Compare
  against `origin/main`, or fast-forward the main checkout.
