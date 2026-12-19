# SPEC: mark ideas "built, not shipped"

Owner of the plan: Atlas. Builder: whoever the pipeline assigns (Python, `factory/` package).

## What it does and who it is for

Today an idea becomes `built` as soon as its build finishes, even when the pull request was never opened
(`pipeline.py:33` puts `unshipped` inside `BUILT`, and `Job.finish()` at `pipeline.py:579` writes `built` for
anything in `BUILT`). On the live `factory.db`, 10 of the 14 `built` ideas have nothing on GitHub. This change
adds an idea status `unshipped`. The status is computed from the idea's builds: `built` only when a build has a
PR or is merged, `unshipped` when the latest build finished without a PR. Shipping later (`reship()`) moves the
idea to `built`. A one-time, idempotent `factory ideas --reconcile` fixes the existing rows, the `/ideas`
dashboard shows `unshipped` with a link to the build page that has the Ship button, and the
`idea-queue-reconcile` skill is rewritten to the new rule. It is for the operator reading `/ideas` and for
Atlas, Scout and Herald, who read `ideas.status` as "delivered".

## Where the code goes (read this first)

The folder was scaffolded from `web-react-vite`, but **this job changes the Python factory, not a new web
app** (see RESEARCH.md, "Template mismatch"). Do not write React or Hono code, and leave the scaffold in this
folder as it is. All code and tests go in the worktree root:

| File | Change |
|---|---|
| `factory/state.py` | new `idea_delivery()` and `reconcile_ideas()`; schema comments |
| `factory/pipeline.py` | `Job.finish()` and `reship()` write the idea status through `idea_delivery()` |
| `factory/cli.py` | `factory ideas --reconcile` |
| `factory/web/app.py`, `factory/web/templates/ideas.html`, `factory/web/static/style.css` | dashboard |
| `skills/idea-queue-reconcile/SKILL.md` | new rule text |
| `tests/test_idea_delivery.py` (new) | `unittest.TestCase` tests, which pytest also runs |

Language and how it runs: Python 3.12, standard-library `sqlite3`, FastAPI + Jinja dashboard (existing).
Run with `python -m factory ...` / `factory serve`. Tests: `python -m unittest discover -s tests` (what CI
runs) and `python -m pytest tests` (what the job asked for), both from the worktree root
`D:\factory\worktrees\internal-mark-ideas-built-not`.

## The rule (one function, used everywhere)

`state.idea_delivery(conn, task_id) -> tuple[str | None, int | None]` returns `(status, build_id)`.
Apply these in order, stopping at the first that matches:

1. `task_id` is `None`, or no `builds` row has that `task_id` → `(None, None)`, which means "leave the idea
   as it is". This is the legacy, pre-pipeline case (#12, #13 on the live DB).
2. Some build of the task has a non-empty `pr_url` **or** `merged = 1` → `("built", <id of the highest such
   build>)`.
3. The latest build (highest `id`) has a status in `pipeline.BUILT` (`pass`, `pass-with-notes`, `unshipped`)
   → `("unshipped", <its id>)`. This includes a `pass` with no `pr_url` (shipping was skipped).
4. Otherwise (the latest is `running`, `error` or `fail`, with no PR anywhere) → `(None, <its id>)`.

Use one aggregate query, or one query ordered by `id`, per task. Do not use a join that returns one row per
build. Avoid importing `pipeline` into `state`: define the finished-status tuple in `state` (or pass it in) and
make `pipeline.BUILT` and `pipeline.SHIPPED` reuse it, so there is only one definition.

Worked examples (the live DB rows, 2026-12-19):

| idea | task | builds | result |
|---|---|---|---|
| 8 | 115 | #11 `unshipped`, no PR | `unshipped`, build 11 |
| 13 | 49 | none | `None`, so the idea stays `built` |
| 19 | 86 | #6 `error`; #7 `pass` + PR #29, merged | `built`, build 7 (one result, not two) |
| 20 | 57 | #4 `pass` + PR #23 | `built`, build 4 |

`state.reconcile_ideas(conn) -> list[tuple[int, str, str]]` looks only at ideas whose status is `built` or
`unshipped`. For each one it computes `idea_delivery(conn, idea.task_id)`. When the result is not `None` and
differs from the stored status, it updates the idea and records `(idea_id, old, new)`. It returns the list of
changes. Ideas that are `new`, `queued` or `dismissed` are never touched.

## Features

1. **Delivery rule.** `idea_delivery()` and `reconcile_ideas()` in `state.py`, as above. Update the schema
   comments: `ideas.status` is `new|queued|built|unshipped|dismissed`, and `builds.status` is
   `running|pass|pass-with-notes|unshipped|fail|error`. Comments only, with no migration, because `status`
   is free text.
2. **Correct write path.** In `Job.finish()`, after `update_build`, set the idea to the `idea_delivery()`
   status. That gives `built` only with a PR, `unshipped` for a finished build without one, and `queued` when
   the build failed, as today. In `reship()`, on success, set every idea with `task_id == b.task_id` and status
   `built` or `unshipped` to `built`. On failure leave them `unshipped`. `tasks.status` stays as it is.
3. **One-time fix: `factory ideas --reconcile`.** It prints one line per change (`#8 built -> unshipped`) and
   then `N ideas changed`. It uses the database from `FACTORY_DB` / `FACTORY_HOME` like every other command.
   `factory ideas --status unshipped` already works through the existing `--status` flag.
4. **Dashboard `/ideas`.**
   - An `unshipped` idea shows the `unshipped` badge, then a link `Ship` (or `build #N`) to `/builds/{build_id}`.
   - The order is: `new` ideas first (current order), then `unshipped` ideas, then everything else (current order).
   - The "on hold" badge gets its own class `b-hold` with a colour that differs from `b-unshipped` in
     `style.css`, so the two states no longer look the same.
5. **Skill text.** Rewrite `skills/idea-queue-reconcile/SKILL.md` (front matter `description` and body). An
   idea whose done task has a build with a PR, or a merged build, is `built`. A finished build without a PR
   is `unshipped`. Ideas with no build row are left alone. Run `factory ideas --reconcile` instead of hand SQL.
   Keep the dismiss and hold sentences.

## Acceptance criteria

Run every command from the worktree root `D:\factory\worktrees\internal-mark-ideas-built-not` unless a step
says otherwise. Tests use a temporary SQLite file through `state.open_db(path)` (or the `tests/_home.py`
throwaway home), and never the live `D:\factory\factory.db`.

1. `python -m unittest discover -s tests` passes and reports **at least 160 tests** (baseline today: 152,
   1 skipped). This shows CI can see the new tests.
2. `python -m pytest tests -q` passes, and `python -m pytest tests/test_idea_delivery.py -q` collects and
   passes the new tests.
3. `tests/test_idea_delivery.py` seeds a temporary database with **one shipped build** (`pass`, `pr_url` set)
   and **one unshipped build** (`unshipped`, no `pr_url`), each on its own task with an idea marked `built`.
   After `reconcile_ideas()` the first idea is `built` and the second is `unshipped`, and the returned list
   holds exactly one change: `(second_id, "built", "unshipped")`.
4. In the same kind of test, an idea whose `task_id` has no builds and status `built` stays `built`, and
   `idea_delivery()` returns `(None, None)` for it.
5. A task with an `error` build followed by a `pass` build with a `pr_url` gives
   `idea_delivery() == ("built", <pass build id>)`. A task whose only build has `merged = 1` and no `pr_url`
   is `built`. A task whose latest build is `pass` with no `pr_url` is `unshipped`. A task whose only build
   is `error` returns status `None`.
6. Running `reconcile_ideas()` a second time on the same database returns an empty list.
7. Ideas with status `new`, `queued` or `dismissed` whose task has an unshipped build are not changed by
   `reconcile_ideas()`.
8. `reship()` with a stubbed `exec` that makes `github.ship` return a `pr_url` moves the idea for that task
   from `unshipped` to `built`. With a stub that returns an error, the idea stays `unshipped`. (Copy the setup
   of the existing `reship` tests in `tests/test_pipeline.py`.)
9. `Job.finish()` called with `status="pass"` and `shipped={"error": "HTTP 401"}` leaves the idea
   `unshipped`, not `built`. With `shipped={"pr_url": "https://example/pr/1"}` the idea is `built`. With
   `status="fail"` it is `queued`.
10. Lock-in test: with auto-build on and the only non-dismissed idea `unshipped`, the daemon's idea picker
    (`daemon.py:388` / `:416` paths) starts no build. `unshipped` never counts as `new`.
11. A web test (`TestClient`, as in `tests/test_web.py`) seeds one `unshipped` idea with a build. `GET /ideas`
    returns 200, contains `b-unshipped` and a link `href="/builds/<id>"`, and lists the unshipped idea before a
    `built` idea. A held `new` idea renders with `b-hold`, not `b-unshipped`.
12. `factory/web/static/style.css` defines `.b-hold`, and its colour rule differs from the `.b-unshipped` rule.
13. CLI on a copy of the live database (read-only on the original):
    ```powershell
    Copy-Item D:\factory\factory.db $env:TEMP\ideas-check.db
    $env:FACTORY_DB = "$env:TEMP\ideas-check.db"; python -m factory ideas --reconcile
    ```
    It changes exactly ideas **8, 9, 10, 14, 15, 21, 22, 25, 26, 27** from `built` to `unshipped` and prints
    `10 ideas changed`. Ideas 12, 13, 19 and 20 stay `built`. A second run prints `0 ideas changed`. (These IDs
    come from the live DB as of 2026-12-19. If rows were added since, the expected set is whatever rule 1–4
    gives, and the checker states the difference.) Remove `FACTORY_DB` afterwards.
14. `skills/idea-queue-reconcile/SKILL.md` no longer says that a done task alone makes an idea `built`. It
    names `unshipped`, `pr_url` / merged and `factory ideas --reconcile`.
15. `grep -n "status=\"built\" if status in BUILT" factory/pipeline.py` finds nothing. The old write path
    is gone.
16. Nothing under `projects/internal/mark-ideas-built-not/` changes except this SPEC.md and the pipeline's
    own notes files (no React/Hono code added).

## Task list for the builder

1. `state.py`: add the finished/shipped status tuples, `idea_delivery()`, `reconcile_ideas()`, and the schema
   comments. Make `pipeline.SHIPPED` / `pipeline.BUILT` reuse them.
2. `pipeline.py`: change the idea write in `Job.finish()` and add the idea update to the `reship()` success
   path.
3. `cli.py`: add `--reconcile` to `factory ideas`.
4. `web/app.py` + `ideas.html` + `style.css`: give each idea a `build_id` from `idea_delivery()`, add the
   unshipped sort tier, the build link, and the `b-hold` class.
5. Rewrite `skills/idea-queue-reconcile/SKILL.md`.
6. Write `tests/test_idea_delivery.py` (criteria 3–11) as `unittest.TestCase` classes. Run both test commands,
   then criterion 13 on a **copy** of the live DB.
7. Do **not** run `--reconcile` against the live `D:\factory\factory.db`. Leave that to the operator after
   merge, and say so in the PR body together with the blocker below.

## Notes for the next steps

- **Blocker outside this job:** `gh auth status` reports an invalid token. All 10 unshipped builds failed with
  `HTTP 401`. The labels become correct, but no Ship button will work until someone runs `gh auth login`. Put
  this in the PR body.
- The job's ID list is wrong in two ways. #13 has no build and its code is on `main`, so it stays `built`.
  #25, #26 and #27 are unshipped and were filed after the job. Criterion 13 uses the corrected list.
- `tasks.status` is still `done` for unshipped builds (`pipeline.py:576`). That is flagged for Atlas and is out
  of scope here.

## Out of scope

- Any React/Vite/Hono code, or changes to the scaffold in this folder.
- Fixing `gh` authentication or actually shipping the 10 unshipped builds.
- Changing `tasks.status` for unshipped builds.
- A SQL migration or hard-coded idea IDs in code.
- Checking branches with `git rev-list main..branch` (that stays in the `ship-gap-audit` skill).
- Changing the `ship-gap-audit` skill, Scout's scoring, or Herald's reports beyond what reading the new status
  gives them for free.
