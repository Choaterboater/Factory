# SPEC: `factory ship-audit`, plus an audit check before the automatic reship

**Read this first: there is no app scaffold.** This job changes the factory's own Python package at the **repo root** of this worktree, not this project folder. This folder only holds RESEARCH.md, SPEC.md and the step reports. Do not create an app here.

| File (repo root) | Change |
|---|---|
| `factory/shipaudit.py` | **new**: `audit()`, `audit_build()`, `format_report()` |
| `factory/github.py` | add `NEVER_COMMIT = ("registry.json", "CATALOG.md")` with exactly this name and value (build 19 defines the same thing, so a later merge is trivial) |
| `factory/pipeline.py` | `BUILT` gains `"needs-rebase"`; `reship()` checks first and takes a `force=False` argument |
| `factory/daemon.py` | `check_github()` reships through the audit |
| `factory/cli.py` | `ship-audit` subcommand; `ship --force` |
| `factory/web/static/style.css`, `factory/web/templates/build.html` | `needs-rebase` badge and notice |
| `tests/test_ship_audit.py` | **new** |

## What it does and who it's for

11 finished builds are waiting as `unshipped` because `gh` is signed out (401). When the login comes back, `check_github()` reships up to 20 of them without looking. A branch that conflicts with main, or that leaves factory code uncommitted in its worktree, then becomes a PR that can't merge or is missing code. `factory ship-audit` runs the `ship-gap-audit` / `worktree-dirty-before-ship` checklist as code, for the operator and for Herald. For every built build it prints commits ahead of and behind the base, tracked files left dirty outside the project, `merge-tree` conflicts, other builds on the same branch, `pr_url` and `gh auth` state. It exits 1 when a person has to act. `check_github()` runs the same function before it reships. Dirty or conflicting builds become `needs-rebase` instead of getting a PR.

## Language, framework, how it runs

Python 3.11+, standard library only, git ≥ 2.38 (`merge-tree --write-tree`). Every git and gh call goes through the existing injectable `exec(args, cwd=None, timeout=...) -> (ok, output)` (`github.run`). Note that `run()` merges stdout and stderr and strips the output. Run the command with `python -m factory ship-audit [--json]`. Run the tests with `python -m unittest discover -s tests` from the repo root (this is what CI runs).

## Features

1. **`audit(conn, repo=None, exec=github.run, auth=None) -> dict`** in `factory/shipaudit.py`. It returns `{"base", "auth", "rows", "needs_person"}` and makes no network calls (never `git fetch`, never `git push`).
2. **`factory ship-audit [--json]`** prints the report (or `json.dumps` of the dict) and exits 1 when `needs_person`, otherwise 0.
3. **`needs-rebase` status.** It counts as built (in `BUILT`). Builds in it are audited again on every check and ship on their own once clean. It has its own badge.
4. **A check before every reship.** `check_github()` ships only clean actionable builds. `reship()` itself runs the check too, unless `force=True` (`factory ship <id> --force`).

## Rules (ordered; the builder implements exactly these)

**R1 Base ref.** In `repo` (default `github.repo_root()`), use `origin/main` if `git rev-parse --verify -q origin/main` succeeds, else `main`. Put the chosen ref in `base`. If there is no repo, `base` is `None` and every git check on a row is `"skipped"`.

**R2 Which builds get rows.** Every build whose `status` is in `pipeline.BUILT` (now `pass`, `pass-with-notes`, `unshipped`, `needs-rebase`), newest first. Builds in other statuses (`fail`, `error`, `running`) get no row of their own, but they do appear in other rows' `same_branch`.

**R3 Row kinds**, decided in this order:
1. `pr_url` set → `kind="info"`. Shown in the report; never counts toward the exit code.
2. Status is `unshipped` or `needs-rebase`, and a **newer** build (higher id) on the same `branch` has a status in `BUILT` → `kind="superseded"`, `superseded_by=<id of the newest such build>`. Info only. Live example: 14 is superseded by 16. Build 13 is *not* superseded by 7, because 7 is older.
3. Status is `unshipped` or `needs-rebase` → `kind="actionable"`.
4. Anything else (for example `pass` without `pr_url`) → `kind="info"`.

**R4 Fields per row**: `id, status, branch, pr_url, merged, kind, superseded_by, ahead, behind, merge, conflicts, dirty, same_branch, problems`.
- `ahead`/`behind`: `git -C repo rev-list --left-right --count <base>...<branch>` prints `"<behind>\t<ahead>"` (the left side is the base). Worked example: base 1 commit past the fork point and branch 2 commits past it gives `"1\t2"`, so behind=1 and ahead=2. If the output can't be parsed (for example the empty output from a fake exec), both are `None`, printed as `?`, and this is **not** a problem.
- `merge` / `conflicts`: run `git -C repo merge-tree --write-tree --name-only <base> <branch>`. If ok → `"clean"`, `[]`. If not ok and the first output line matches `^[0-9a-f]{40}$` (or 64 hex characters) → `"conflict"`, and `conflicts` = the following non-blank lines up to the first blank line. The list may be empty: a modify/delete conflict still counts as a conflict. Otherwise → `"error"`, `conflicts=[]`. Verified on this machine: `merge-tree --write-tree main nosuch` exits 1 and prints `merge-tree: nosuch - not something we can merge`, so a bad ref must come out as `error`, not `conflict`.
- Before the merge check, if `git -C repo rev-parse --verify -q <branch>` fails → problem `no-branch`, `merge="skipped"`.
- `dirty`: the worktree root is `Path(dir).parents[2]`. If that folder or `dir` doesn't exist → problem `no-worktree`, `dirty=[]`. Otherwise, run `git -c core.quotepath=off diff --name-only HEAD` with `cwd=<worktree root>` (tracked files only; do **not** parse `git status --porcelain`, because `run()` strips its first column). Then drop paths under `projects/<customer>/<project>/`, the path `.github/workflows/<customer>-<project>.yml`, and every name in `github.NEVER_COMMIT`. What's left is `dirty`.
- `same_branch`: `["#<id> <status>", ...]` for every *other* build with the same `branch`, any status, in ascending id order. Example for 13: `["#6 error", "#7 pass"]`.
- `problems` (only for `kind="actionable"`, otherwise `[]`): in this order, `no-worktree`, `no-branch`, `dirty`, `conflict`, `merge-error`.

**R5 `needs_person`** is True when any actionable row has problems, or when `auth["ok"]` is false **and** at least one actionable row exists. `auth` is the `auth` argument if given, else `github.auth_status(exec)`. Behind counts, conflicts on info/superseded rows and duplicate `pr_url`s (builds 1 and 3 both have PR #19) never set it. Live example: `disk-report` (build 3, merged) conflicts with main and must not make the command exit 1.

**R6 Text report** (`format_report(result) -> str`). Line 1 is `base: <ref or none>`. Line 2 is `gh auth: ok` or `gh auth: signed out (<detail>)`. Then one line per row:
`#<id> <status> <branch> ahead=<n|?> behind=<n|?> merge=<clean|conflict|error|skipped> dirty=<count> pr=<url or -> [same-branch=<#a,#b>]` followed by a verdict: `OK`, `INFO`, `SUPERSEDED by #<n>`, or `NEEDS PERSON: <problem codes, comma-joined>`. Under a row, list each conflict path as `  conflict: <path>` and each dirty path as `  dirty: <path>`. The last line is `needs a person: yes|no`.

**R7 `check_github()`** keeps its auth/event logic. When auth comes back (the same condition as today), it calls `shipaudit.audit(conn, exec=..., auth=now)` and, for up to 20 actionable rows:
- If `problems` contains `dirty` or `conflict`: `update_build(status="needs-rebase", error=<reason>)`. The reason is `"conflicts with <base>: <paths or 'see merge-tree'>"` and/or `"dirty outside project: <paths>"`, joined with `"; "` and capped at 300 characters. Emit one `kind="ship", level="warning"` event naming the build. Do **not** call `reship()`.
- Any other problem: emit a warning event and skip it. Status is unchanged.
- No problems: `pipeline.reship(...)`, exactly as today.
Superseded and info rows are never reshipped.

**R8 `reship(conn, id, *, cfg=None, exec=github.run, force=False)`** accepts `needs-rebase` (it is in `BUILT`). If `pr_url` is set it returns as today. If `force` is false, it runs `audit_build(conn, id, exec=exec)` (the R4 row for one build). If that row has `dirty` or `conflict`, it sets `needs-rebase` and the reason as in R7, emits the event and returns the row **without** calling `github.ship`. Otherwise it continues as today. `factory ship <id> --force` passes `force=True`.

## Acceptance criteria

All of these run on this PC. Tests build throwaway repos with `tempfile` + `git init -b main`, fake `origin/main` with `git update-ref refs/remotes/origin/main <sha>`, add worktrees with `git worktree add -b factory/<x> <tmp>/worktrees/<x>`, and use a temp `factory.db`. The `exec` they pass forwards `git` commands to `github.run`, **records every call**, returns `(False, "blocked in tests")` for `git push` and `git fetch`, and fakes every `gh` command (auth ok/401, `pr create` → a fake URL).

1. `python -m unittest discover -s tests` passes and runs **at least 164 tests** (152 today, plus at least 12 new ones in `tests/test_ship_audit.py`, a `unittest.TestCase` that imports `_home` first).
2. A clean branch 2 ahead and 1 behind `origin/main` gives a row with `ahead=2`, `behind=1`, `merge="clean"`, `dirty=[]`, `problems=[]`, `kind="actionable"`.
3. With local `main` stale and `origin/main` ahead, `base == "origin/main"` and behind counts against it. With no `origin/main` ref, `base == "main"`.
4. A branch that edits the same line as `origin/main` gives `merge="conflict"` with the file in `conflicts` and `problems == ["conflict"]`. A modify/delete conflict also gives `merge="conflict"`.
5. A build whose branch ref doesn't exist gives `problems` containing `no-branch` and never `conflict`. Calling the merge classifier directly with output `merge-tree: nosuch - not something we can merge` and `ok=False` gives `"error"`.
6. A tracked file modified in the worktree outside the project (for example `factory/x.py`) appears in `dirty`, and `problems` contains `dirty`. Changes inside `projects/<c>/<p>/`, the project's workflow file, and `registry.json`/`CATALOG.md` give `dirty == []`.
7. A build whose `dir` is missing gives `no-worktree`.
8. Two `unshipped` builds on one branch: the older one is `kind="superseded"` with `superseded_by` = the newer id, and neither row's `same_branch` is empty. An `unshipped` build newer than a merged `pass` build on its branch stays `actionable`.
9. A merged `pass` build with `pr_url` whose branch conflicts is `kind="info"`, `problems=[]`, and `needs_person` is False (when no actionable problems exist and auth is ok).
10. `needs_person` is True with auth faked as 401 and one clean actionable build. It is False with auth 401 and zero actionable builds.
11. `python -m factory ship-audit` (in-process `cli.main([...])` with `FACTORY_HOME` pointed at a temp repo and db) returns 1 when there is a conflicting actionable build and 0 when everything is clean. The text output contains `base: origin/main`, `#<id>`, `NEEDS PERSON: conflict` and `needs a person: yes`. `--json` output parses with `json.loads` and has the keys `base, auth, rows, needs_person`.
12. `check_github()` going from signed out to signed in, with one clean, one conflicting and one dirty `unshipped` build: the clean one ends `pass` with a `pr_url`. The other two end `needs-rebase` with `error` starting `conflicts with` / `dirty outside project`. The recorded calls hold exactly **one** `gh pr create`, for the clean branch's `--head`. There is one warning event per needs-rebase build.
13. After the conflict from #12 is fixed in the test repo (the branch is rebased), the next sign-in transition ships that `needs-rebase` build (`pass`, `pr_url` set).
14. `reship()` on a conflicting build without `force` leaves it `needs-rebase` and records no `git push`/`gh` call. With `force=True` it reaches `github.ship` (the recorded exec shows `git commit`). `retry()` on a `needs-rebase` build raises `PipelineError` (it is built).
15. A `needs-rebase` build's idea and task stay `built`/`done`. Check that `"needs-rebase" in pipeline.BUILT`.
16. No test calls the real `gh`, `git push` or `git fetch`. Every test that uses the recording exec asserts that no call starting with `["gh"]` was forwarded to `github.run`, and that no `push`/`fetch` happened.
17. The existing tests `test_signed_out_github_leaves_the_build_unshipped_until_reship` and `test_unshipped_builds_ship_when_github_comes_back` pass **unchanged** (`FakeGit` answers `(True, "")` to everything, which must read as clean with `ahead/behind=None`).
18. The build page renders for a `needs-rebase` build (FastAPI `TestClient`, as in `tests/test_web.py`): the response contains `needs-rebase` and the build's `error` text. `style.css` has a `.b-needs-rebase` rule whose colour is not `var(--working)`.
19. `python -m factory --help` lists `ship-audit`. `python -m factory ship --help` lists `--force`.
20. Nothing is left uncommitted outside this project: `git status --short -- factory tests skills scripts` in this worktree is empty, or every file it lists is in `git diff --name-only origin/main...HEAD`.

## Builder task list

1. Add `NEVER_COMMIT` to `github.py`. Add `"needs-rebase"` to `BUILT` in `pipeline.py`.
2. Write `factory/shipaudit.py`: R1–R6. Keep `_classify_merge(ok, output)` and `_ahead_behind(output)` as small pure functions so criteria 5 and 17 test them directly.
3. Change `reship()` (R8) and `check_github()` (R7). Add the CLI `ship-audit [--json]` and `ship --force`.
4. Add the badge CSS (use `var(--bad)` or `--thinking`, not `--working`) and the `build.html` lines: the ship button and a notice for `needs-rebase`.
5. Write `tests/test_ship_audit.py` with a throwaway-repo helper and the recording exec. Cover criteria 2–18.
6. Run the full suite under `unittest discover`. Then run `python -m factory ship-audit` against the real home **read-only**, and paste its output into TESTS.md as a dated observation. Expect 16 to be actionable, 14 superseded, 3 info, and exit 1 while `gh` is 401. Don't turn that into a test.
7. Before marking it done: run `git merge-tree --write-tree origin/main HEAD`, and repeat it against `factory/internal-factory-ship-root-code` and `factory/internal-mark-ideas-built-not` (they touch `pipeline.reship`/`cli.py`). Note any conflicts in the build report. Then do criterion 20.

## Check on a live system (doesn't block this build)

- After `gh auth login`, the daemon's next `check_github()` ships the clean unshipped builds and marks any dirty or conflicting one `needs-rebase`. Today none is expected (RESEARCH P6).

## Out of scope

- Detecting squash-merged branches (`git cherry` / `commit-tree` tricks). Info rows already never fail the exit code.
- `git fetch` or any network refresh of `origin/main` inside the audit.
- Rebasing automatically, or resolving conflicts.
- Untracked files as "dirty" (the job says tracked files), and build 19's `SHARED_DIRS`/`build_paths` commit logic. Don't port it here.
- A dashboard page for the audit. Only the badge and notice on the build page are in scope.
- Changing the live `factory.db` rows (14/16 and the others) by hand.
