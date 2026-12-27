# RESEARCH: scripts-reship-pending-py

**Research folder was empty.** `research/SOURCES.md` shows 0 items from HN, GitHub and Stack Overflow; Reddit and
Bluesky returned 403; X and Firecrawl were skipped. The query was built from the generic folder name ("scripts
reship pending py reship every"). This is the eighth empty run caused by that query builder. Instead I measured the
real target (`D:\factory\factory.db`, the git repo, `gh`, `factory.cli ship`) and ran two web searches. All numbers
below were measured on 2026-12-27.

## Who wants this and why

- **The factory owner (single user).** 25 builds are `unshipped`. Every one failed with
  `pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)`. After the one manual fix
  (`gh auth login -h github.com`), they need one command that turns all of that finished work into PRs, instead of
  25 hand-typed `factory ship <id>` calls.
- **Shell / Atlas automation.** The ship step is the only thing between "built" and "delivered", and that gap has now
  blocked several proposal rounds. A script that refuses to run until auth works, and stops cleanly at the first
  401, can run safely on a schedule or straight after login.

## Measured facts that change the design

| # | Fact | Evidence | Consequence |
|---|---|---|---|
| F1 | **22 branches, not 20.** 25 unshipped builds; three branches are shared (builds 14/16, 17/28, 26/29). The job counted before builds 30–32 existed. | `select max(id),branch from builds where status='unshipped' group by branch` | Never hard-code a count. The newest unshipped build per branch is computed at runtime. Tests must not assert 20. |
| F2 | **The status value is `unshipped`** and isn't in the schema comment (`running\|pass\|fail\|error`). `pipeline.BUILT = ("pass","pass-with-notes","unshipped")`. | `factory/db.py` schema, `factory/pipeline.py:32-33` | Select on `status='unshipped'` exactly. The test DB fixture must use that literal. |
| F3 | **Local `main` is 9 days stale** (`883e206`, 2026-12-18) compared with `origin/main` (`26e0b36`, 2026-12-27). Ahead counts against local `main` are inflated: `ai-history-search-your` is 10 against `main` but 1 against `origin/main`. | `git rev-parse main origin/main`, per-branch `rev-list --count` | Run `git fetch origin` first, then compare against **`origin/main`** by default (add a `--base` option). A branch whose work was merged upstream would show >0 against stale local `main` and get a duplicate PR. All 22 are still >0 against `origin/main` today, so nothing is skipped right now. |
| F4 | **`factory ship` output is parseable.** It prints `build #N: <status> <pr_url or error>` on stdout. It exits 0 only when a `pr_url` exists, and 1 otherwise. A bad id prints `no build #N` on stderr with exit 1, in about 0.24 s. | `factory/cli.py:294-304` (`cmd_ship`), live run of `python -m factory.cli ship 99999` | Detect a 401 by searching stdout+stderr for `401` / `Requires authentication`. Read the PR URL from the stdout line. Exit 1 without a 401 means "this build failed, keep going". |
| F5 | **`reship` is idempotent and already exists on committed `main`** (`pipeline.py:606` on main, `669` in the dirty tree). It returns early if `pr_url` is set, and on failure it writes `status=unshipped, error=...` back. | `git show main:factory/pipeline.py` | The script needs no DB writes of its own: read only, and let `ship` own all state. Re-running after a partial stop is safe. |
| F6 | **`git push` works; only `gh` is broken.** All 24 `factory/*` heads are on origin (`git ls-remote`), and every error is at the `pr create` stage. | `git ls-remote --heads origin 'factory/*'` | A git push succeeding is no sign that gh works. The pre-check has to be gh itself. |
| F7 | **`gh auth status` fails with exit 1** (not the documented 4) and writes to stderr: `X Failed to log in to github.com account Choaterboater (default)`. No `GH_TOKEN`/`GITHUB_TOKEN` in env. gh 2.83.1. | Live run | Treat **any non-zero** exit as not logged in. Fake `gh` in tests should exit 1 with that stderr. Print a one-line message that includes the fix command `gh auth login -h github.com`. |
| F8 | **`gh auth status` passing doesn't guarantee `gh pr create` works.** There are reports of a 401 on GraphQL while status says logged in (an empty Authorization header inside agent sessions, or a stale env token overriding the keyring). | [Claude Code issue: gh pr create empty auth header (HTTP 401)](https://claudeissues.com/issue/52664-gh-pr-create-sends-empty-authorization-header-inside-claude-code-session-http-40); [gh-auth-status man page (exit codes 0/1/2/4)](https://man.archlinux.org/man/gh-auth-status.1.en); [cli-agent-spec gh report: invalid GH_TOKEN can exit 0](https://cli-agent-spec.github.io/evaluations/gh/report-issues/) | Stopping at the first 401 is the real safety net, not the pre-check. Without it, a passing pre-check followed by a 401 rewrites the error on all 22 builds. It needs its own test. |
| F9 | **Every build `dir` still exists**, and `ship` must run with the factory importable (cwd = repo root or `FACTORY_HOME`). `FACTORY_DB` / `FACTORY_HOME` env vars are honoured by `factory/config.py`. | `os.path.isdir` over all unshipped rows; `factory/config.py:11-19` | The script takes `--db` (default `$FACTORY_DB` or `$FACTORY_HOME/factory.db`) and `--repo` (default `$FACTORY_HOME`). It passes the same DB to the child via `FACTORY_DB`, so tests with a temporary DB never touch the real one. |
| F10 | **Reused branches.** `shortlinks-api`, `factory-status-light` and `nes-cart-jukebox` each had an earlier `pass` build whose PR (#19, #23, #29) is merged. | `select id,pr_url,merged from builds where id in (1,4,7)` | Select only `status='unshipped'` rows, so the old `pass` rows on the same branch don't count. If a PR is already open for a branch, `gh pr create` fails with "already exists": a plain failure, not a 401, so the script continues. |
| F11 | **The factory's own `cli.py` and `pipeline.py` have uncommitted edits** (+241/+65 lines on main's worktree). | `git status --short -- factory` | This confirms the job's standalone-script choice. Call the CLI as a subprocess and never import `factory`. |

## Top pain points / feature requests (from measured data, since research/ was empty)

1. **One login, 22 manual commands.** No bulk reship exists; `factory ship` takes one id (`cli.py:506`).
2. **A silent, repeated 401.** The same error is written to 25 rows over about 9 days with no gate in front of it
   (F6, F7). Requested: refuse to start, in one clear line, when gh is logged out.
3. **Duplicate rows per branch** (F1). Shipping 14 and then 16 on the same branch is wasted work, and the older row
   reads as unshipped forever. Requested: newest per branch only. Older rows stay as they are, and the table reports
   them as `superseded by #N` so the count adds up.
4. **Burning the error log** (F8). If auth breaks mid-run, every later build gets its error rewritten. Requested:
   stop at the first 401.
5. **Stale base produces false "ahead"** (F3). This isn't in the job, but it's the biggest correctness risk found.

## Existing tools people use or compare

| Tool | What it does | Weakness for this job |
|---|---|---|
| `python -m factory.cli ship <id>` (ours) | Pushes the branch and opens a PR for one build; updates DB/CRM; idempotent | One id at a time; no auth gate; nothing picks the newest per branch |
| `gh pr create` in a shell loop | What people normally do for bulk PRs | Skips our DB/CRM updates (`reship` writes `pr_url`, status, CRM delivered note). Never bypass `factory ship`. |
| `gh auth status` / `gh auth token` / `gh api user` | Login checks | Exit codes don't match the docs (F7 vs man page: 4); status can pass while pr create 401s (F8) |
| git-town / ghstack / spr | Stacked-PR tools | Built for stacks of dependent commits, not for replaying a failed ship step for independent branches. Not a fit. |

There's no external tool to compete with. This is factory glue, and its value is getting the guards right.

## Recommendations: what we must build

1. **Gate, then plan, then act, with `--dry-run`.** Steps: `gh auth status` (any non-zero exit → one stderr line,
   `gh is not logged in: run gh auth login -h github.com`, exit 1) → `git fetch origin` (a warning if it fails, not
   fatal) → select the newest `unshipped` build per branch → skip branches with `rev-list --count <base>..<branch>`
   = 0 → ship. `--dry-run` prints the plan and calls neither gh nor ship, so the owner can check the list of 22
   before anything runs. In dry-run, report the auth state but don't fail on it.
2. **Default base `origin/main`, with `--base` to override** (F3). If `origin/main` is missing, fall back to `main`
   and say so. If a branch is missing locally, use `origin/<branch>`; if both are missing, record the row as
   `error: branch not found` and continue.
3. **Stop at the first 401, and mark the rest.** Match `401` or `Requires authentication` in the child's
   stdout+stderr. Rows after it are listed as `not attempted (stopped at 401)`, and the exit code is 1. Any other
   failure is recorded and the run continues. Process builds oldest id first so the oldest work lands first.
4. **Ship only through `python -m factory.cli ship <id>`** as a subprocess (`sys.executable`, cwd = `--repo`,
   `FACTORY_DB` passed through), with a per-call timeout (e.g. 300 s). Never import `factory` and never write the DB
   (F5, F11).
5. **A table plus `--json`.** Columns: build, branch, ahead, result (PR URL / `skipped: 0 ahead` / `superseded by #N`
   / error / `not attempted`). End with a summary line `shipped X, skipped Y, failed Z, not attempted W`. Exit 0 only
   if nothing failed. `--json` emits the same rows for Atlas and Shell.
6. **Tests that pin the guards** (fake `gh`, `git` and `factory` executables on PATH; on Windows, use `.cmd` shims or
   point `--python`/`--gh` at fake scripts; temporary SQLite DB with `status='unshipped'` rows):
   - auth fails → exactly one stderr line, exit 1, ship never called;
   - 3 builds on one branch → only the max id is shipped;
   - 0-ahead branch → skipped, not shipped;
   - the second ship returns a 401 → the third is never called and is listed as not attempted;
   - a non-401 failure → the run continues;
   - the count comes from the DB (a fixture with 5 rows produces 5 lines, and no 20 hard-coded anywhere).

   Apply break-it-check: flip the 401 stop and the `> 0` comparison and confirm a test fails.

## Notes for the plan/build steps

- The scaffold is `cli-python` (package `scripts_reship_pending_py`, console script `scripts-reship-pending-py`). The
  job names the deliverable `scripts/reship_pending.py`. Build the logic in the package (`core.py` pure functions:
  select, plan, parse the ship output; `cli.py` handlers), and mention in the README that it can be run from the
  factory root with `--repo D:\factory`. Don't write into the factory's root `scripts/` folder: it's outside this
  project's CI path filter and touches dirty `main`.
- CI runs on Linux and Windows. Fake executables need a `.cmd` shim on Windows; an injectable command prefix
  (`--gh`, `--python`) is simpler and keeps the tests cross-platform.
- The user still has to run `gh auth login -h github.com` themselves. The script can't fix auth, only guard against
  it.
