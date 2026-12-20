# SPEC: shipping commits the factory code a build changed

Atlas, 2026-12-20. Customer: internal. Based on RESEARCH.md (Scout) and on checks Atlas ran today against the repo.

## Read this first: the scaffold is the wrong target

This folder holds a `scripts-powershell` scaffold. **This job is a Python change to the factory at the repo root.
Don't write it in PowerShell, and don't touch `src/Toolkit.psm1`.**

| File (repo root = `D:\factory\worktrees\internal-factory-ship-root-code`) | Change |
|---|---|
| `factory/github.py` | `SHARED_DIRS`, `NEVER_COMMIT`, `changed()`, `build_paths()`, scoped staging, runtime-file revert, dirty-tree guard in `ship()` |
| `factory/pipeline.py` | `Job.ship()` (line ~488) and `reship()` (line ~630) call `github.build_paths()` |
| `tests/test_ship_paths.py` | real git in a temp repo, fake `exec` for push/gh (unittest, like the rest of `tests/`) |
| `projects/internal/factory-ship-root-code/` | only `SPEC.md` and README notes; the PowerShell scaffold stays unchanged |

## What it does and who it is for

`Pipeline.ship()` and `reship()` currently stage only `projects/<customer>/<project>/` and its workflow file. A
build whose real work is in `factory/`, `tests/`, `skills/` or `scripts/` then opens a PR with no code in it, and
the push succeeds without any warning. Meanwhile, runtime files the factory rewrites while it runs (`registry.json`, `CATALOG.md`) end up in every
branch: builds 15, 16 and 18 each carry the same +1017/−267 line diff of those two files. After this change a ship
commits the factory directories the build touched, never commits or keeps the runtime files, and **refuses to
push** when tracked changes would be left behind. This is for Atlas and Herald (and the user reviewing PRs). A PR
that says "shipped" should then contain the code.

## Facts checked today (2026-12-20). Use them; don't re-derive them

- `origin/fix/ship-factory-paths` (Patch, commit `14f934a`) already adds `SHARED_DIRS`, `NEVER_COMMIT`,
  `changed()`, `build_paths()`, `_under()`, a guard, and 6 tests in `tests/test_ship_paths.py`. **Merge it into this
  branch first and build on it.** Don't rewrite it (RESEARCH §4.1).
- Full suite on `main` today: `python -m unittest discover -s tests` gives **152 tests, OK (skipped=1)**. The fix
  branch adds 6, so 158.
- **Correction to RESEARCH §2.5:** `registry.json` and `CATALOG.md` are tracked and are **not** in `.gitignore`
  (it has 15 lines and neither name is in it). The live copies are read from `config.home()` (`factory/scanner.py:16-22`),
  i.e. the main checkout, not from build worktrees. Restoring them inside a worktree is therefore safe.
- Builds 15, 16 and 18 are `unshipped` (`pr create failed: HTTP 401`). Their `factory/*.py` changes are **already
  committed** on their branches, and their worktrees are clean under `factory tests skills scripts`. The thing still
  wrong with them is the registry/CATALOG diff (RESEARCH gap G1).
- `run()` strips output, so `git status --porcelain` loses its first column. Use `git diff --name-only` and
  `git ls-files --others --exclude-standard` (the fix branch already does this). The job text says "git status
  --porcelain"; the name-only listing gives the same information and is what we use.

## Language, framework, how it runs

Python 3 (the factory package), standard library only. Tests use `unittest` and run under CI's command
`python -m unittest discover -s tests` from the repo root. The tests use real `git` in a `tempfile` repo, and a
fake `exec` that answers `git push` and `gh ...` without touching the network (the `GitButFakeRemote` class on the fix branch).

## Features

1. **Ship the factory dirs the build touched** (job text; fix branch). `build_paths(cwd, rel, workflow)` returns
   the project folder, the workflow (if each exists), and each of `factory`, `tests`, `skills`, `scripts` that has
   tracked changes or untracked, not-ignored files. Untracked files count too: new test files are untracked (the
   `mark-ideas-built-not` build showed this), which is why this goes beyond the job's "tracked changes". Both
   `Job.ship()` and `reship()` use it.
2. **Scoped, clean staging** (RESEARCH G2, G4, pain point 3). `github.ship()` first clears the index
   (`git reset -q`), then stages with explicit exclusions on **every** add:
   `git add -A -- <paths...> ":(exclude)registry.json" ":(exclude)CATALOG.md"`. When `paths` is empty or None,
   use `.` as the path (old "add everything" behaviour, minus the runtime files).
3. **Remove runtime-file noise already on the branch** (RESEARCH G1, G5). Before committing, `ship()` finds the base:
   the first of `origin/<cfg.base>`, `<cfg.base>` that `git rev-parse --verify -q` resolves. It then computes
   `mb = git merge-base HEAD <base>`. For each file in `NEVER_COMMIT` where `git diff --name-only <mb> HEAD -- <file>`
   is non-empty, it runs `git checkout <mb> -- <file>`, which stages the base version. The ship commit then reverts the noise,
   so `git diff <base>...HEAD` no longer lists the file. If no base resolves, it skips this step silently. This
   runs in `ship()` and so covers both fresh ships and reships.
4. **Dirty-tree guard** (job text; RESEARCH §2.4). After the commit, when `paths` is non-empty: if any tracked file
   that differs from `HEAD` (`git diff --name-only HEAD`) is outside `paths` and isn't in `NEVER_COMMIT`, return
   `{**out, "error": "uncommitted changes outside the project: " + ", ".join(first 20)}`, and **do not** call
   `git push` or `gh`. Use the job's exact prefix (RESEARCH G3) and drop the fix branch's wording. The guard
   runs before the "shipping disabled" check, as on the fix branch. `reship()` already stores `error` as
   `builds.error` with status `unshipped`, so no change is needed there.

## Acceptance criteria

Run everything from the worktree root unless a criterion says otherwise.

1. `git log main..HEAD --oneline` contains commit `14f934a` (or a merge of `origin/fix/ship-factory-paths`).
2. `python -m unittest discover -s tests` passes with **≥ 163 tests** (152 + 6 from the fix branch + ≥ 5 new), 0
   failures and 0 errors.
3. `python -m unittest tests.test_ship_paths -v` lists a passing test for each of criteria 4 to 10.
4. **Root-file change, fresh ship:** temp repo with base commit on `main`; branch modifies `factory/pipeline.py`,
   adds untracked `tests/test_new.py`, and changes `projects/internal/thing/x.txt`. After
   `build_paths()` and `ship()`: `git show --name-only HEAD` lists all three, the result has `pushed: True`, and no `error`.
5. **No factory change:** with only the project folder changed, `build_paths()` returns exactly
   `["projects/internal/thing", ".github/workflows/internal-thing.yml"]` (the workflow exists in the fixture) and
   contains none of the shared dirs.
6. **Runtime files are never committed:** with `registry.json` and `CATALOG.md` dirty in the worktree, both for a
   non-empty `paths` and for `paths=[]`, the ship commit (`git show --name-only HEAD`) lists neither, and the
   result has no `error`.
7. **Pre-staged file outside paths:** `README.md` is modified and `git add README.md` has run before `ship()`. The
   commit doesn't contain `README.md`, the result's `error` starts with exactly
   `"uncommitted changes outside the project: "` and names `README.md`, `pushed` is `False`, and the fake exec
   recorded **no** `git push` and no `gh` call.
8. **Dirty-tree guard on unstaged change:** `agents/a/MEMORY.md` is modified (tracked, outside all paths). Same
   outcome as 7: the error names `agents/a/MEMORY.md`, and nothing is pushed.
9. **Reship of an existing branch removes runtime noise:** on branch `factory/x`, an earlier commit already changed
   `registry.json`, `CATALOG.md` and `factory/research.py`. Calling `ship()` again (the reship path) gives:
   `git diff --name-only main...HEAD` contains `factory/research.py` and contains neither `registry.json` nor
   `CATALOG.md`. The result has `pushed: True`.
10. **`reship()` end to end:** a test that calls `pipeline.reship(conn, build_id, exec=fake)` against a temp-repo
    worktree (`<wt>/projects/internal/thing`) and a builds row with `status="unshipped"` (in `pipeline.BUILT`)
    and a `branch`, where `factory/github.py` is modified but not committed. Afterwards `factory/github.py` is in
    `git show --name-only HEAD`, the row's status is `pass`, and its `pr_url` is the fake PR URL.
11. Untracked files outside `paths` (e.g. `notes.txt` at the root) **don't** block the push and aren't committed.
12. The scaffold is unchanged: `git diff --name-only main...HEAD -- projects/internal/factory-ship-root-code/src projects/internal/factory-ship-root-code/scripts projects/internal/factory-ship-root-code/tests`
    prints nothing, and `pwsh -NoProfile -File build.ps1 -Task Test` (run in the project folder) still passes.
13. **worktree-dirty-before-ship:** `git status --short -- factory tests skills scripts` prints nothing, or every
    file it lists is in `git diff --name-only main...HEAD`.
14. `git diff --name-only main...HEAD` lists neither `registry.json` nor `CATALOG.md`.

## Builder task list (owner: builder; done = criteria 1–14 pass)

1. `git merge --no-edit origin/fix/ship-factory-paths` into this branch. Run the suite; expect 158 OK.
2. In `github.ship()`: add `git reset -q`, the exclusion pathspecs on the add (feature 2), the merge-base revert of
   `NEVER_COMMIT` files (feature 3), and change the guard's message to the job's prefix (feature 4).
3. Update the fix branch's guard tests to the new error text, then add tests for criteria 4–11 in
   `tests/test_ship_paths.py`, reusing its fixture.
4. Run the full suite and the project's `build.ps1 -Task Test`.
5. **Commit the root files on this branch by hand** (`factory/github.py`, `factory/pipeline.py`,
   `tests/test_ship_paths.py`). This build ships through the *old* `ship()`, which would leave them behind
   (RESEARCH, notes for the next step). Then check criteria 13 and 14.

## Check after merge (does not block this build)

Needs `gh auth login`. Scout asked (task #175) to hold login until this fix is merged, because login reships 10
builds automatically. After the merge and login: reship builds 15, 16 and 18. For each one,
`gh pr diff <url> --name-only` must include `factory/*.py` and must not list `registry.json` or `CATALOG.md`.
Expected files: 15 has `research.py` and `daemon.py`; 16 has `scanner.py` and `daemon.py`; 18 has `state.py`,
`cli.py`, `pipeline.py` and `web/app.py`. Before logging in, also check that the other 7 unshipped worktrees are
clean under `factory tests skills scripts`. The new guard will refuse to push them otherwise, so they won't merge
empty, but they will need a hand commit.

## Out of scope

- Untracking `registry.json`/`CATALOG.md` on `main` (`git rm --cached` + `.gitignore`). It's a better long-term fix,
  but it changes how new worktrees and the scanner see those files; file it as its own idea.
- Running the real reship of 15/16/18, `gh auth login`, or opening PRs from this build.
- Any PowerShell code in this project's `src/`, `scripts/` or `tests/`.
- Fixing the research topic query (build 15 does that).
- Changing `reship()`'s status handling, the web UI or Herald's messages beyond the new error string.
