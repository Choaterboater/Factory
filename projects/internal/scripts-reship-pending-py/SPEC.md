# SPEC: scripts-reship-pending-py

Owner of the build: **Shell**. Planner: Atlas, 2026-12-27.

> **Scaffold note.** The `cli-python` template fits. Its demo `greet` and `report` subcommands (and their tests) are
> removed and replaced by a single `reship` subcommand. The job names the deliverable `scripts/reship_pending.py`.
> That file is created **inside this project** (`projects/internal/scripts-reship-pending-py/scripts/reship_pending.py`)
> as a thin wrapper. Nothing is written into the factory's root `scripts/`, `factory/` or `factory.db`.

## What it does and who it is for

After `gh` loses its login, every finished build ends up `unshipped` with
`pr create failed: HTTP 401: Requires authentication`. Today that is 25 builds on 22 branches. Once the owner runs
`gh auth login -h github.com` again, this tool turns all of them into PRs with one command. It refuses to start
(one clear line, exit 1) while `gh auth status` fails. It picks the newest `unshipped` build per branch and lists
older ones on the same branch as superseded. It skips branches with 0 commits ahead of the base. It ships each build
by calling `python -m factory.cli ship <id>` as a subprocess, and stops at the first 401 so the error log isn't
rewritten on every row. It ends with a table (build, branch, ahead, result), or JSON for Atlas and Shell automation.
It is for the factory owner and for the factory's own automation.

## Language, framework, how it runs

- Python >= 3.11, standard library only (`argparse`, `sqlite3`, `subprocess`, `shutil`, `json`, `pathlib`).
- Package `scripts_reship_pending_py`, console script `scripts-reship-pending-py`, subcommand `reship`.
- Run from the factory root: `scripts-reship-pending-py reship --repo D:\factory` (add `--dry-run` first).
  Or: `python projects/internal/scripts-reship-pending-py/scripts/reship_pending.py --repo D:\factory`.
- Install `python -m pip install -e ".[dev]"`, lint `python -m ruff check .`, test `python -m pytest -q`.

### CLI contract

```
scripts-reship-pending-py reship [--repo DIR] [--db FILE] [--base REF] [--no-fetch]
                                 [--dry-run] [--json] [--timeout SECONDS]
```

| Option | Default | Meaning |
|---|---|---|
| `--repo` | `$FACTORY_HOME`, else the current directory | Factory repo: cwd for `git` and for the `ship` child |
| `--db` | `$FACTORY_DB`, else `<repo>/factory.db` | Opened **read-only** (`Path.resolve().as_uri() + "?mode=ro"`, `uri=True`) |
| `--base` | `origin/main`; if that ref is missing, `main` with a one-line stderr note `base origin/main not found, using main` | Ref for the ahead count |
| `--no-fetch` | off | Skip `git fetch origin`. Without it, a failed fetch prints one stderr warning and the run goes on |
| `--dry-run` | off | Print the plan only. **Calls neither `gh` nor `ship`.** Planned rows show `would ship` |
| `--json` | off | One JSON document on stdout (shape below) instead of the table |
| `--timeout` | `300` | Seconds per `ship` call. On timeout the row is `failed` with detail `timeout after <N>s`, and the run goes on |

Order of a real run:
1. Check the DB file exists. If not: stderr `error: database not found: <path>`, exit 2, and the file must still not exist.
2. Gate (skipped in `--dry-run`): `gh` is found with `shutil.which("gh")`.
   - Not found: stderr exactly `gh not found on PATH: install GitHub CLI and run gh auth login -h github.com`, exit 1.
   - `gh auth status` exits non-zero (any code; the real one is 1): stderr exactly
     `gh is not logged in: run gh auth login -h github.com`, nothing on stdout, exit 1. No git or ship call happens after it.
3. `git fetch origin` unless `--no-fetch`.
4. Select: `SELECT id, branch FROM builds WHERE status = 'unshipped'`. Per branch, the max id is **planned**. Every
   other row on that branch is `superseded` with detail `superseded by #<max id>`. Nothing is hard-coded about counts.
5. For each planned build, **ascending id**: resolve the branch ref (`git rev-parse --verify --quiet <branch>`, else
   `origin/<branch>`). If neither exists: `failed`, detail `branch not found`, continue. Ahead = `git rev-list --count
   <base>..<ref>`. Ahead 0: `skipped`, detail `0 ahead of <base>`.
6. Ship: `[sys.executable, "-m", "factory.cli", "ship", str(id)]`, cwd = `--repo`, env = current env plus
   `FACTORY_DB=<resolved db path>`.
   - Exit 0: `shipped`; `pr_url` = the first `https://` token in stdout (the real line is
     `build #N: <status> <pr_url>`); detail = that URL.
   - Non-zero and stdout+stderr contains one of `AUTH_FAILURE_MARKERS = ("HTTP 401", "Requires authentication")`:
     `failed`, detail = the child's last non-empty output line, and **stop**. Every later planned row is
     `not_attempted`, detail `not attempted (stopped at 401)`.
   - Any other non-zero: `failed`, detail = the child's last non-empty output line; continue.
7. Print the table or JSON. Exit 0 if no row is `failed` or `not_attempted`, else 1. A dry-run exits 0.

Never import `factory`; never write to the DB (the `ship` child owns all state).

### Output

Table (stdout): a header line containing `build`, `branch`, `ahead` and `result`, then one line per row, all
unshipped rows sorted by build id ascending, superseded rows included. Each row line starts with `#<id>`. The
result column shows the `pr_url` for shipped rows, otherwise the detail. The last line is exactly:

```
shipped <a>, skipped <b>, failed <c>, not attempted <d>, superseded <e>
```

(In dry-run, a planned row counts as neither: the last line is `would ship <n>, skipped <b>, failed <c>, superseded <e>`.)

JSON (`--json`), one document:

```json
{"base": "main", "dry_run": false,
 "rows": [{"build": 8, "branch": "factory/x", "ahead": 3, "status": "shipped",
           "pr_url": "https://github.com/o/r/pull/1", "detail": "https://github.com/o/r/pull/1"}],
 "summary": {"shipped": 1, "skipped": 0, "failed": 0, "not_attempted": 0, "superseded": 0, "would_ship": 0}}
```

`status` is one of `shipped | skipped | failed | not_attempted | superseded | would_ship`. `ahead` is an int, or
`null` when it wasn't computed (superseded, branch not found, not attempted). `pr_url` is null unless shipped.

## Features

1. **Auth gate.** `gh auth status` must pass before anything else runs; failure is one stderr line with the fix.
2. **Newest-per-branch plan from the DB.** Computed at runtime, with superseded rows reported so the totals add up
   (25 = 22 planned + 3 superseded on the 2026-12-27 snapshot).
3. **Ahead filter against a fresh base.** `git fetch origin`, base `origin/main` (fallback `main`, override `--base`);
   0-ahead branches are skipped.
4. **Ship loop that stops at the first 401.** Subprocess `factory.cli ship`, per-call timeout, other failures continue.
5. **Report.** Table plus summary line, `--json`, `--dry-run`, and the `scripts/reship_pending.py` wrapper.

## Test harness (the builder must use this shape; it is proven to work on Windows)

- **Fake `gh`:** a conftest helper `make_exe(bin_dir, "gh", python_source)` writes `gh.py` plus, on Windows,
  `gh.cmd` containing `@"<sys.executable>" "%~dp0gh.py" %*`; on POSIX, a file `gh` with shebang `#!<sys.executable>`,
  mode 0o755. Tests prepend `bin_dir` to `PATH` with `monkeypatch.setenv`. The fake logs its argv to a file, so tests
  can assert it was or wasn't called. Logged-out fake: stderr `X Failed to log in to github.com account test (default)`, exit 1.
- **Fake `factory`:** a package `<repo>/factory/__init__.py` + `<repo>/factory/cli.py` inside the temp repo. The child
  runs with cwd = repo, so `python -m factory.cli` picks it up ahead of any installed `factory`. It reads a JSON
  behaviour file (`id -> {stdout, stderr, exit}`, default exit 0 with
  `build #<id>: pass https://github.com/o/r/pull/<id>`), and appends `<id> <FACTORY_DB>` to a log file. Paths
  come from env vars set by the test.
- **Real `git`** in `tmp_path/repo`: `git init -b main`, commit with `-c user.name=t -c user.email=t@t`, and create
  branches with N extra commits. No `origin` remote, so tests pass `--no-fetch` (or check the fetch warning) and the
  base falls back to `main`.
- **Temp DB:** the `builds` table created with the real schema (copy the `CREATE TABLE builds` statement from
  `D:\factory\factory.db`, as printed in RESEARCH/planning), rows inserted per test.
- **Snapshot fixture (already written while planning, don't regenerate):** `tests/fixtures/builds_2026-12-27.json`,
  33 rows of `{id, branch, status, has_pr}` from the live DB. sha256 of the file:
  `bceccb50f0699281e3ecc4b0a094335b6af3aabe4c168ac15268a63dd99fd5fe`.

## Acceptance criteria

Run everything from this project directory, with the dev install active.

1. `python -m ruff check .` exits 0 and `python -m compileall -q src scripts` exits 0.
2. `python -m pytest -q` exits 0 with at least 14 tests passing, none skipped on this machine (Windows).
3. `scripts-reship-pending-py --help` lists `reship` and does not list `greet` or `report`.
   `grep -rn "def greet\|def file_report" src tests` prints nothing.
4. `scripts-reship-pending-py reship --help` shows every option in the CLI contract table: `--repo`, `--db`,
   `--base`, `--no-fetch`, `--dry-run`, `--json`, `--timeout`.
5. `pyproject.toml` `[project].dependencies` is still `[]`, and `grep -rn "import factory\|from factory" src scripts`
   prints nothing.
6. **Auth gate (test).** A logged-out fake `gh`: exit 1, stdout empty, stderr is exactly one line
   `gh is not logged in: run gh auth login -h github.com`, and the fake `factory` log is empty (ship never called).
7. **gh missing (test).** `PATH` set to a dir holding no `gh`, while `sys.executable` is still used for ship: exit 1,
   stderr exactly `gh not found on PATH: install GitHub CLI and run gh auth login -h github.com`, ship never called.
8. **DB missing (test).** `--db <tmp>/nope.db`: exit 2, stderr starts with `error: database not found:`, and
   `<tmp>/nope.db` does not exist afterwards.
9. **Newest per branch (test).** Builds 3, 5 and 9 `unshipped` on one branch (ahead > 0), plus build 2 `pass` with a
   pr_url on the same branch: the fake factory log contains exactly `9`; JSON rows show 3 and 5 as `superseded` with
   detail `superseded by #9`; build 2 is not in the rows at all.
10. **Snapshot plan (test).** Loading `tests/fixtures/builds_2026-12-27.json` into a temp DB (all branches created
    1 commit ahead) with `--dry-run --json`: 22 rows `would_ship` with build ids exactly
    `[8, 9, 10, 11, 12, 13, 15, 16, 18, 19, 20, 21, 22, 23, 24, 25, 27, 28, 29, 30, 31, 32]`, 3 rows `superseded` with
    ids `[14, 17, 26]`, 25 rows in total, and neither fake `gh` nor fake `factory` was called. The same test asserts
    the fixture's sha256 equals the value above (hash the raw bytes; the file has LF line endings, so a checkout
    that turns them into CRLF changes the hash. Add `tests/fixtures/*.json -text` to this project's `.gitattributes`).
11. **0 ahead (test).** A branch with no commits beyond `main`: row `skipped`, detail `0 ahead of main`, `ahead` 0,
    not in the factory log; exit 0 if nothing else failed.
12. **Stop at first 401 (test).** Three planned builds 4, 6, 8; the fake factory returns exit 1 with stdout
    `build #6: unshipped pr create failed: HTTP 401: Requires authentication (https://api.github.com/graphql)` for 6.
    The factory log is exactly `4`, `6` in that order; row 8 is `not_attempted` with detail
    `not attempted (stopped at 401)`; exit 1.
13. **Other failure continues (test).** Builds 4, 6, 8; 6 returns exit 1 with
    `build #6: unshipped pr create failed: a pull request for branch "x" already exists`. All three are in the log;
    6 is `failed`, 4 and 8 are `shipped` with their URLs; exit 1.
14. **No false 401 from an id (test).** Build **401** fails with an "already exists" message (no auth marker), and a
    later build 402 exists on another branch: 402 is still shipped.
15. **Child gets the temp DB (test).** Every line in the factory log ends with the resolved temp DB path passed as
    `--db`, and the temp DB file's sha256 is identical before and after a full (non-dry) run.
16. **Table output (test).** A non-JSON run with one shipped, one skipped and one superseded row prints a header line
    containing `build`, `branch`, `ahead` and `result`, row lines starting with `#`, the PR URL on the shipped row,
    and the last stdout line exactly `shipped 1, skipped 1, failed 0, not attempted 0, superseded 1`.
17. **Base fallback and fetch warning (test).** In the temp repo (no `origin`), a run without `--no-fetch` and
    without `--base` still completes. stderr contains a fetch warning line and
    `base origin/main not found, using main`, and JSON `base` is `"main"`.
18. **Branch not found (test).** A planned build whose branch exists neither locally nor as `origin/<branch>`:
    `failed` with detail `branch not found`; the run continues with the next build.
19. **Timeout (test).** With `--timeout 1` and a fake factory that sleeps 5 s for one build: that row is `failed` with
    detail `timeout after 1s` and the next build is still shipped.
20. **Wrapper (test).** `subprocess.run([sys.executable, "scripts/reship_pending.py", "--help"])` exits 0 and its
    output contains `--dry-run`. It works without the package installed: it puts `../src` on `sys.path` and calls
    `main(["reship", *sys.argv[1:]])`.
21. **Break-it check, recorded in `TESTS.md`.** By hand: (a) remove the `break` after the 401, (b) change ahead
    `== 0` to `< 0`, (c) select `min(id)` instead of `max(id)` per branch, (d) drop the `gh auth status` return-code
    check. Each must turn at least one test red. Record the failing test name for each, then restore the code.
22. **Live dry-run, read-only (manual, on this PC).** From this directory:
    `scripts-reship-pending-py reship --repo D:\factory --dry-run --no-fetch --base origin/main` exits 0. It prints
    25 row lines, 3 of them superseded (14, 17, 26), plus a summary line starting `would ship`. The `would ship` count
    is 22 minus any branch it reports as 0 ahead or not found. `D:\factory\factory.db` modification time is unchanged.
    (Do **not** run without `--dry-run` against the live DB as part of testing; that would open real PRs.)

## Task list for the builder (Shell)

1. Delete `greet`/`file_report` from `core.py`, the two demo subparsers from `cli.py`, and the demo tests. Set the
   package docstring/description to one short sentence.
2. `core.py` (pure, no subprocess): `AUTH_FAILURE_MARKERS`, `plan_builds(rows) -> (planned, superseded)`,
   `parse_ship_result(exit_code, stdout, stderr) -> (status, pr_url, detail, is_auth_failure)`,
   `summarise(rows)`, `format_table(rows, dry_run)`. Unit-test each directly.
3. New `runner.py` (side effects): read-only DB load, gh gate, git fetch/rev-parse/rev-list, ship subprocess with
   timeout. Every external call goes through one small `run(cmd, cwd, env, timeout)` helper.
4. `cli.py`: `_cmd_reship(args) -> int` plus the `reship` subparser with the options in the contract. Return exit
   codes; no `sys.exit` in handlers.
5. `scripts/reship_pending.py` wrapper (criterion 20), and `.gitattributes` with `tests/fixtures/*.json -text`.
6. `tests/conftest.py` with `make_exe`, fake factory package, temp git repo and temp DB fixtures; tests for criteria
   6-20. Use `tests/fixtures/builds_2026-12-27.json` as is.
7. README: usage, the "run `gh auth login -h github.com` first" step, dry-run first, and exit codes. `TESTS.md` with
   the break-it results (criterion 21). Run criterion 22 and paste its summary line into TESTS.md.

## Out of scope

- Fixing `gh` auth, or calling `gh auth login`/`gh auth refresh` for the user.
- Opening PRs directly with `gh pr create`, or writing to `factory.db` (only `factory ship` changes state).
- Editing the factory's `factory/cli.py`, `pipeline.py` or root `scripts/` folder, or adding a `factory reship-all` command.
- Retrying failed builds, re-running builds, or touching `pass`/`fail`/`error` rows.
- Closing or deduplicating PRs that already exist; "already exists" is reported as a plain failure.
- Parallel shipping, scheduling, or notifications.
- Any criterion about CI, real PR creation, or the live `gh` login state.
