# factory ship-audit

`factory ship-audit` runs the ship-gap-audit / worktree-dirty-before-ship checklist as code. For every
built build that has no pull request yet, it reports:

- how many commits the branch is ahead of and behind main
- tracked files left dirty in the worktree outside the build's project
- merge conflicts from `git merge-tree --write-tree`
- any other build on the same branch
- the `pr_url`
- whether `gh` is signed in

It exits 1 when a person has to act. The daemon's automatic reship now runs the same audit first. A build
that is dirty or conflicting becomes `needs-rebase` and gets no pull request, because that pull request
couldn't merge.

The code is part of the factory package at the **repo root**. This folder holds only the spec, the
research and these notes.

| File (repo root) | What |
|---|---|
| `factory/shipaudit.py` | `audit()` (`:141`), `audit_build()` (`:130`), `blocking_reason()` (`:159`), `format_report()` (`:181`) |
| `factory/pipeline.py` | `BUILT` gains `needs-rebase` (`:34`); `reship(..., force=False)` audits first (`:608`); `mark_needs_rebase()` (`:665`) |
| `factory/daemon.py` | `check_github()` (`:206`) reships through the audit via `Daemon.reship_waiting` (`:222`) |
| `factory/cli.py` | `ship-audit [--json]` (`cmd_ship_audit`, `:307`), `ship <id> --force` (`:346`) |
| `factory/github.py` | `NEVER_COMMIT = ("registry.json", "CATALOG.md")` (`:20`) |
| `factory/web/templates/build.html`, `factory/web/static/style.css` | `needs-rebase` badge, notice and ship button on the build page |
| `tests/test_ship_audit.py`, `tests/test_ship_audit_sentinel.py` | 20 builder tests + 30 QA tests against throwaway git repos in a temp dir; no network |

## Install

You need Python 3.11+ and git 2.38+ (for `merge-tree --write-tree`). Herald checked with Python 3.14.0 and
git 2.55.0.windows.2. From the repo root:

```
pip install -e ".[dev]"   # fastapi + httpx for the dashboard tests; the audit itself is stdlib only
```

## Run

From the repo root. `FACTORY_HOME` chooses the factory home; the default is the checkout.

```
python -m factory ship-audit          # text report; exit 1 when a person has to act
python -m factory ship-audit --json   # {"base", "auth", "rows", "needs_person"}
python -m factory ship 16             # audited first: a dirty or conflicting build becomes needs-rebase
python -m factory ship 16 --force     # skip the audit and open the pull request anyway
```

The audit is read-only and never fetches or pushes. Its base is `origin/main` as last fetched, or `main` if
there is no `origin/main`. Run `git fetch` first if you want up-to-date behind counts.

Each row reads `#<id> <status> <branch> ahead= behind= merge=clean|conflict|error|skipped dirty=<n> pr=<url|-> [same-branch=#a,#b]`,
followed by a verdict:

- `OK`: ready to ship.
- `NEEDS PERSON: <codes>`: the codes are `no-worktree`, `no-branch`, `dirty`, `conflict` and `merge-error`.
- `SUPERSEDED by #n`: a newer built build is on the same branch.
- `INFO`: the build already has a PR, or it is a `pass` without one. Info rows never change the exit code.

The exit code is 1 when any actionable row has a problem, or when gh is signed out while builds are
waiting.

"Dirty" means tracked files changed against `HEAD` (`git diff --name-only HEAD`, `shipaudit.py:65`). Files
under the build's own `projects/<customer>/<project>/`, its `.github/workflows/<customer>-<project>.yml`
and the `NEVER_COMMIT` files don't count. Untracked files don't count either.

What happens when the daemon reships (`daemon.py:233-242`):

- A `dirty` or `conflict` row is marked `needs-rebase`, with the reason (300 characters at most) in
  `builds.error`.
- A row with only `no-worktree`, `no-branch` or `merge-error` is not reshipped. It gets a warning event
  and keeps its status.
- At most 20 rows are reshipped per sign-in.

Builds marked `needs-rebase` still count as built: their task stays `done` and their idea stays `built`.
They ship at the next GitHub sign-in if the audit finds them clean, or when someone runs
`factory ship <id>` or presses the build page's button.

Live run on this machine (2026-12-20, `FACTORY_HOME=D:/factory python -m factory ship-audit`): **exit 1**
with 17 rows and `gh auth: signed out (- The token in default is invalid.)`. The sha1 of `factory.db` was
the same before and after the run. The gh 401 is the only reason for the exit code. Build 14 shows
`SUPERSEDED by #16` (both are on `internal-spam-filter-into-scanner`), and build 3's conflict with main is
`INFO` only because it already has a PR. TESTS.md has the full output.

## Test

From the repo root (this is what CI and the gate run):

```
python -m unittest discover -s tests
```

Herald's re-run on HEAD `e1e512a` (Python 3.14.0, repo root):

```
Ran 202 tests in 110.824s
OK (skipped=1)
```

Only the ship-audit tests: `Ran 50 tests in 63.816s`, `OK`.

The one skip is the existing `test_templates.test_no_enclosing_repo_is_standalone` ("temp dir is inside a
git repository on this machine"). It is not related to this change.

To run only the ship-audit tests (50 tests):

```
python -m unittest discover -s tests -p "test_ship_audit*.py"
```

## What testing and review found

**TESTS.md (Sentinel): PASS, all 20 criteria.**

- Full suite: 202 tests, OK (skipped=1).
- Mutation check: making `reship_waiting` ignore the blocking reason (`if reason:` → `if False:`) fails 3
  tests.
- One test was fixed during QA. The criterion 17 check (existing tests unchanged) flagged the two
  newly committed test files. It now uses `--diff-filter=MDR`, and a real edit to an existing test still
  fails it.
- Merge check against other open branches: this branch merges cleanly with `origin/main` and with build 19
  (`internal-factory-ship-root-code`). It **conflicts in `factory/pipeline.py` with build 18**
  (`internal-mark-ideas-built-not`), because both edit `reship`. Whichever of the two merges second needs a
  manual rebase.

**REVIEW.md (Sentinel, round 3): PASS, no open problems.**

- The one earlier finding was fixed by Patch (FIXES.md): the 9 factory files hadn't been committed on the
  branch. They are now committed, and `git status --short -- factory tests skills scripts` is empty.

Known limits (the review's "Later" items, checked against the code):

- **`needs-rebase` builds are re-audited only when gh goes from signed out to signed in.**
  `check_github()` calls `reship_waiting` only on that transition (`daemon.py:217-219`), not on every check.
  Until then, use `factory ship <id>` or the build page button.
- **A manual `factory ship <id>` audits only actionable rows.** `problems` is filled only when
  `kind == "actionable"` (`shipaudit.py:127-128`). So a superseded build, or a `pass`/`pass-with-notes`
  build without a `pr_url`, is shipped by `reship()` without the dirty/conflict block.
- **Local `main` in this worktree is stale** (883e206 vs `origin/main` 2b3a237). The audit prefers
  `origin/main`, so the feature isn't affected, but compare against `origin/main` when you diff by hand.
