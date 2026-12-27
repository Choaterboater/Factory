# scripts-reship-pending-py

Reship every unshipped factory build once `gh` is logged in again.

When `gh` loses its login, every finished build ends up `unshipped` with
`pr create failed: HTTP 401: Requires authentication`. Once you log in again, this tool
turns them all into PRs with one command:

1. Refuses to start while `gh auth status` fails (one stderr line, exit 1).
2. Reads `builds` from `factory.db` **read-only** and picks the newest `unshipped` build per branch.
   Older unshipped builds on the same branch are reported as `superseded by #N`.
3. Runs `git fetch origin`, then skips branches that are 0 commits ahead of `origin/main`
   (falls back to `main` if `origin/main` is missing; override with `--base`).
4. Runs `python -m factory.cli ship <id>` for each build (cwd = the repo, `FACTORY_DB` = the DB it read),
   in ascending id order, and **stops at the first HTTP 401** so the error log isn't rewritten on every row.
5. Prints a table (build, branch, ahead, result) and a summary line, or JSON with `--json`.

Customer: **internal** · Template: `cli-python` · Python >= 3.11, stdlib only.

## Install

```sh
python -m venv .venv
.venv\Scripts\activate            # POSIX: . .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Run

Log in first, then always look at the plan before a real run:

```powershell
gh auth login -h github.com
scripts-reship-pending-py reship --repo D:\factory --dry-run
scripts-reship-pending-py reship --repo D:\factory
```

Without installing, from the factory root or anywhere:

```powershell
python projects\internal\scripts-reship-pending-py\scripts\reship_pending.py --repo D:\factory --dry-run
```

| Option | Default | Meaning |
|---|---|---|
| `--repo DIR` | `$FACTORY_HOME`, else current dir | Factory repo: cwd for `git` and for the `ship` child |
| `--db FILE` | `$FACTORY_DB`, else `<repo>/factory.db` | Builds DB, opened read-only |
| `--base REF` | `origin/main` (fallback `main`) | Ref for the ahead count |
| `--no-fetch` | off | Skip `git fetch origin` (a failed fetch only warns) |
| `--dry-run` | off | Print the plan only; calls neither `gh` nor `ship` |
| `--json` | off | One JSON document on stdout |
| `--timeout S` | `300` | Seconds per `ship` call; a timeout fails that row and the run goes on |

Row statuses: `shipped`, `skipped` (0 ahead), `failed` (ship error, timeout, branch not found),
`not_attempted` (after a 401), `superseded`, `would_ship` (dry-run).

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Every planned build shipped or was skipped (a dry-run always exits 0) |
| 1 | `gh` missing or logged out, or any row `failed` / `not_attempted` |
| 2 | Database not found, or bad arguments |

Re-running after a partial stop is safe: `factory ship` returns early for builds that already have a PR.

## Test

```sh
python -m ruff check .
python -m pytest -q
```

Tests use a real temporary git repo, a temporary `builds` DB with the real schema, a fake `gh`
on `PATH` and a fake `factory` package in the temp repo. They never touch `D:\factory\factory.db`
or open real PRs. See `TESTS.md` for the break-it check. Tests need `git` >= 2.28 (`git init -b main`).

## Results (Herald, 2026-12-27)

Run on Windows 11, Python 3.14.0, git 2.55, after the final edit:

| Check | Result |
|---|---|
| Fresh install in a new venv from a clean copy (no `.venv`, no caches) | `pip install -e ".[dev]"` exit 0; `scripts-reship-pending-py --version` → `0.1.0` |
| `python -m ruff check .` | `All checks passed!` (project venv and fresh copy) |
| `python -m pytest -q -rs` | `39 passed`, 0 skipped (project venv and fresh copy) |
| Live dry-run: `python scripts/reship_pending.py --repo D:\factory --dry-run --no-fetch` | exit 0, `would ship 22, skipped 0, failed 0, superseded 3`; `factory.db` mtime unchanged |

GATES.md shows 24 passed because the gate ran before Sentinel added the 15 tests in
`tests/test_acceptance.py`. `test_c3_console_script_help_lists_reship_only` skips itself when the
console script isn't next to `sys.executable` (CI's Windows runner, which has no venv). Criterion 3 is
still covered there by `test_help_lists_reship_only`. CI (Linux + Windows) runs when the PR opens.

**20 or 22 builds?** The job text says 20. The live DB has 25 unshipped builds: #14/#16, #17/#28 and
#26/#29 share branches, so 3 are superseded and 22 are planned. The tool counts at runtime, and
SPEC.md, TESTS.md and REVIEW.md all agree on 22.

### What testing and review found

- **TESTS.md** (Sentinel): all 22 criteria PASS. The break-it check reverted 4 guards (stop after 401, 0-ahead
  skip, newest-per-branch, auth gate), and each one turned tests red.
- **REVIEW.md** (Sentinel): no problems. The "Later" items below are known limits. None of them affects
  a normal run against `D:\factory`.

### Known limitations (REVIEW.md "Later")

1. **A `--db` file with no `builds` table crashes** with a traceback ending in
   `sqlite3.OperationalError: no such table: builds` (I reproduced this with an empty file). Point `--db`
   at the real `factory.db`, or leave it at the default.
2. **`gh auth status` and `git fetch origin` have no timeout.** A credential prompt or a hung network call
   blocks the run before anything ships. Run `gh auth status` yourself first. If the network is
   unreliable, add `--no-fetch` and pass `--base main` or an already-fetched `origin/main`.
3. **On Windows, `--timeout` may run over** if `factory ship` starts a `gh` or `git` grandchild that
   keeps the pipes open. This is rare. Ctrl+C, then re-run. Re-running is safe.
4. **A non-existent `--repo` shows every row as `branch not found`** instead of a clear error. Check the path.
5. **PR URLs keep trailing punctuation** (`https://x/pull/5)` if the line ever puts the URL in brackets).
   Today's `ship` output has no brackets, so this doesn't happen yet.

## Layout

```
src/scripts_reship_pending_py/core.py    # pure logic: plan, parse ship result, summary, table
src/scripts_reship_pending_py/runner.py  # side effects: read-only DB, gh gate, git, ship subprocess
src/scripts_reship_pending_py/cli.py     # argparse wiring for the reship subcommand
scripts/reship_pending.py                # standalone wrapper (no install needed)
tests/                                   # pytest; fixtures/builds_2026-12-27.json is the live snapshot
```
