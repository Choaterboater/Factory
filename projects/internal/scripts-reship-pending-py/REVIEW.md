PASS

# Review: scripts-reship-pending-py (Sentinel, 2026-12-27)

Judged against SPEC.md. I didn't change any code.

## What I checked

- `python -m ruff check .` → All checks passed. `python -m compileall -q src scripts` → exit 0.
- `python -m pytest -q -rs` → 39 passed, 0 skipped (Windows 11, project `.venv`).
- Fixture sha256 is `bceccb50…5fe`, matching the spec. `.gitattributes` has `tests/fixtures/*.json -text`.
- `[project].dependencies = []`. `src` and `scripts` never import `factory`.
- Live dry-run through the wrapper (`scripts/reship_pending.py --repo D:\factory --dry-run --no-fetch --base origin/main`)
  → exit 0, last line `would ship 22, skipped 0, failed 0, superseded 3`. `factory.db` mtime was the same before and after (1798382629).
- I read `core.py`, `runner.py`, `cli.py` and the wrapper line by line against the order of a real run in the spec (steps 1–7):
  - The DB check runs first and exits 2 without creating the file.
  - The gate is skipped in dry-run. It returns before fetch or git, and any non-zero `gh auth status` fails it.
  - The fetch warning and the `origin/main` → `main` fallback note match the spec text.
  - Max id per branch is planned and the rest are `superseded by #<max>`. Planned builds run in ascending id order.
  - Branch resolution tries local, then `origin/`. A 0-ahead branch is skipped.
  - The ship child gets `sys.executable -m factory.cli ship <id>`, cwd = repo and `FACTORY_DB` = the resolved path.
  - Auth markers are checked in stdout and stderr only, never against the id. The run stops and later builds are `not_attempted`.
  - On timeout the build is marked failed and the run goes on.
  - Exit codes, table, summary line and JSON shape all match.
- The DB is opened read-only via `as_uri() + "?mode=ro"`, `uri=True`.
- TESTS.md's break-it record covers all four of criterion 21's mutations, and each one turns tests red.

## Problems

None.

## Later

1. `core.py:13`: `_URL_RE = r"https://\S+"` keeps trailing punctuation. `build #5: pass (https://x/pull/5)` gives
   `https://x/pull/5)`. The real `ship` line has no brackets, so nothing breaks today. Fix: strip `).,;'"` from the end of the match.
2. `runner.py:63` (`load_unshipped`): a DB file that has no `builds` table (an empty or wrong file passed to `--db`)
   crashes with `sqlite3.OperationalError: no such table: builds`. Fix: catch `sqlite3.Error` in `_cmd_reship` and
   print `error: cannot read builds from <path>: <msg>`, exit 2.
3. `runner.py:74` (`gh_gate`) and `cli.py:42` (`git fetch origin`) run with no timeout. A credential prompt or a
   hung network call blocks the run before anything ships. Fix: pass something like `timeout=30` and treat a timeout
   like a failure (logged out for the gate, a warning for fetch).
4. `runner.py:30` (`run`), Windows only: when the timeout fires, `subprocess.run` kills the child and then calls
   `communicate()`. If `factory ship` started a grandchild (`gh`, `git`) that still holds the pipes, that call can
   block longer than `--timeout`. This is rare. Fix: use `Popen` and kill the process tree with `taskkill /T /F`.
5. A non-existent `--repo` turns every build into `branch not found`, because git fails with an OSError. That is
   misleading but harmless. Fix: check `repo.is_dir()` next to the DB check and exit 2.
6. The job text says "20 builds". The spec and the live DB say 22 planned (25 unshipped minus 3 superseded), and the
   code computes the number at runtime, so this is correct.
7. CI (`.github/workflows/internal-scripts-reship-pending-py.yml`, Linux + Windows) couldn't be run from here. The
   workflow and the whole project folder are untracked (`?? ./`), and nothing under `src`, `tests` or `scripts` is
   ignored. The ship step must `git add` both the project folder and the workflow file.
