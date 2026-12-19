# mark-ideas-built-not

**Mark ideas "built, not shipped".** The `ideas` table showed #8, #9, #10, #13, #14, #15, #21 and #22 as
`built`, but their builds were `unshipped` with no `pr_url`, so the factory treated undelivered work as delivered.
Now an idea counts as `built` only once a build of its task has a pull request (`pr_url`) or is `merged`. A
finished build with neither makes the idea **`unshipped`**. The dashboard, the CLI and the
`idea-queue-reconcile` skill all use this rule.

Customer: **internal** · Template: `web-react-vite` (Vite + React client, Hono API)

## Where this change lives

This job changes the Python factory at the worktree root. The React/Hono scaffold in this folder is unchanged
(see SPEC.md, "Where the code goes").

| File | Change |
|------|--------|
| `factory/state.py` | `SHIPPED` / `FINISHED` status tuples (`:104`), `idea_delivery()` (`:220`), `reconcile_ideas()` (`:238`) |
| `factory/pipeline.py` | `Job.finish()` (`:569`) and `reship()` (`:608`) set the idea status from the builds |
| `factory/cli.py` | `factory ideas --reconcile` |
| `factory/web/app.py`, `templates/ideas.html`, `static/style.css` | `/ideas`: `unshipped` badge with a "Ship build #N" link to the build page, unshipped sort tier (new → unshipped → the rest), held ideas get a `b-hold` badge |
| `skills/idea-queue-reconcile/SKILL.md` | the new rule: a done task alone no longer makes an idea `built` |
| `tests/test_idea_delivery.py` | builder's tests (17), on a temporary SQLite database |
| `tests/test_idea_delivery_qa.py` | QA tests (15), including a Hypothesis reference model of the rules |

### The rule (`state.idea_delivery(conn, task_id)`)

For the task's builds, newest first:

1. the highest-id build with a non-blank `pr_url` or status `merged` → `built` (with that build's id)
2. otherwise, if the latest build finished (`pass`, `pass-with-notes` or `unshipped`) → `unshipped`
3. otherwise (the latest build is still running or failed) → `None`: `reconcile_ideas()` leaves the idea alone,
   and `Job.finish()` sends it back to `queued`
4. an idea with no builds (or no `task_id`) keeps its status

`reconcile_ideas()` applies this only to ideas that are `built` or `unshipped`. Ideas that are `new`, `queued` or
`dismissed` are never touched, and a second run changes nothing. The daemon pickers select only `status="new"`
ideas, so an `unshipped` idea is never rebuilt automatically.

## Install, run and test

From the worktree root (`D:\factory\worktrees\internal-mark-ideas-built-not`). Use a Python that has `pytest`
(and `hypothesis` if you want the reference-model test to run, not be skipped). These were run for this release with
`C:\Python314\python.exe`:

```powershell
python -m pytest tests/test_idea_delivery.py tests/test_idea_delivery_qa.py -q   # 32 passed (~15 s)
python -m unittest discover -s tests       # as CI (factory.yml) runs it: Ran 184 tests, OK (skipped=1) (~40 s)
python -m pytest tests -q                  # 183 passed, 1 skipped, 18 subtests passed (~40 s)
```

The skipped test is the Hypothesis model in `test_idea_delivery_qa.py`, which skips itself when `hypothesis`
isn't installed (CI installs only `.[dev]`). Under unittest it always reports as skipped.

Fix existing rows. Try it on a copy first. `FACTORY_DB` selects the database (`factory/config.py:19`):

```powershell
Copy-Item D:\factory\factory.db $env:TEMP\ideas-check.db
$env:FACTORY_DB = "$env:TEMP\ideas-check.db"; python -m factory ideas --reconcile; Remove-Item Env:FACTORY_DB
python -m factory ideas --status unshipped     # list them (point FACTORY_DB at the same copy to see the result)
```

On a copy of the live DB (2026-12-19) this printed `#8, #9, #10, #14, #15, #21, #22, #25, #26, #27 built -> unshipped`,
`10 ideas changed`. A second run printed `0 ideas changed`. #12, #13, #19 and #20 stay `built` because their tasks have a
build with a PR. (#13 from the original list does have one, so it is correctly left as `built`.)

The scaffold in this folder still passes its own gates (re-run 2026-12-19):

```sh
npm install
npm run build      # typecheck, client -> dist/, server -> dist-server/   (exit 0)
npm test           # Vitest: 7/7 pass
npm run dev        # API on :8787 + Vite on :5173, /api proxied
npm start          # production: one Node process serves the API and dist/
```

## What testing and review found

**TESTS.md** (Sentinel): all 16 spec criteria PASS. Nine planted bugs each failed at least one QA test (for
example ignoring `merged`, not stripping `pr_url`, picking the lowest-id build, `reship()` touching ideas of
any status, removing the unshipped sort tier). Findings:

- The builder's `DashboardTest.test_ideas_page_shows_unshipped_with_a_ship_link` still passes without the
  unshipped sort tier. The QA test `test_c11_*` catches that case. This is a gap in that test only, not a code bug.
- Behaviour change: if a task already had a build with a PR and a rebuild then fails, `Job.finish()` now leaves
  the idea `built` (it used to set `queued`). This follows the spec.

**REVIEW.md** (Sentinel): no problems. Later items:

- `factory/pipeline.py:644`: `reship()` writes idea status with inline SQL instead of a `state` helper.
- `factory/web/app.py:652`: `/ideas` runs one `idea_delivery()` query per built/unshipped idea. That is fine at
  around 30 ideas, but would need a grouped query if the table grows to thousands.
- `factory/web/templates/ideas.html:36`: the Ship link for an `unshipped` idea is in the status column, and the
  actions column has no button. Click "Ship build #N" to open the build page and ship it there.

## Known limits and operator steps

- **Run `python -m factory ideas --reconcile` once on the live DB after merge.** Expect the 10 ideas above to
  become `unshipped`. It is safe to run again (`0 ideas changed`).
- **`gh` auth is invalid (HTTP 401)**. That is why all 10 builds are unshipped. The labels are correct now, but
  shipping from the build page fails until someone runs `gh auth login` (check it with `gh auth status`).
- `tasks.status` stays `done` for unshipped builds. That is out of scope here and has been flagged for Atlas.
- The project CI workflow `.github/workflows/internal-mark-ideas-built-not.yml` only builds this unchanged scaffold.
  The real tests run in `factory.yml`. Check that it is green on the PR.

## Scaffold layout

| Path | What |
|------|------|
| `src/` | React client (`App.tsx`, `api.ts` fetch helpers) |
| `server/app.ts` | Hono API routes (`/api/health`, `/api/greeting`) |
| `server/index.ts` | Node entry: serves static files and listens on `PORT` |
| `test/` | Vitest tests |

| Variable | Default | Purpose |
|----------|---------|---------|
| `PORT` / `API_PORT` | `8787` | API/server port (Vite proxies `/api` to `API_PORT` in dev) |
