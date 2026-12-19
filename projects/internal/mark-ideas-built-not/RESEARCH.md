# RESEARCH: mark ideas "built, not shipped"

## Evidence base (read this first)

`research/` is empty. Every source returned 0 items or failed (Reddit 403, Bluesky 403, X and Firecrawl
had no keys; HN, GitHub and Stack Overflow found 0 items for "mark ideas built not shipped"). That is
expected: this job changes the factory itself, not a public product. So the evidence below comes from:

1. **The live `D:\factory\factory.db`** (opened read-only, 2026-12-19) and the factory code in this worktree.
2. **Two web searches** on how established trackers separate "done" from "merged" (cited inline).

**Template mismatch:** this folder was scaffolded from `web-react-vite`, but the job is a change to the
Python `factory/` package (`pipeline.py`, `state.py`, `web/app.py`, the `ideas.html` template, and
`skills/idea-queue-reconcile/SKILL.md`). The planner should target those files, not build a new React app.

## Who wants this and why

- **Atlas and the auto-build loop.** `daemon.py:388` and `daemon.py:416` only pick up ideas with
  `status='new'`. A `built` idea is treated as finished forever, so an unshipped one is never looked at again.
- **Scout and Herald.** Their daily scans and reports read `ideas.status`. The `ship-gap-audit` skill exists
  only because `built` can't be trusted.
- **The operator on `/ideas`.** A green "built" badge appears on work that never reached GitHub. The only way
  to find this out is the build page.

## The real problem, measured on the live DB

The root cause is one line. `pipeline.py:33` defines `BUILT = SHIPPED + ("unshipped",)`, and
`Job.finish()` (`pipeline.py:579`) writes `ideas.status = "built"` for any status in `BUILT`. So an
`unshipped` build marks its idea `built`. `reship()` (`pipeline.py:606`) never touches the idea, so
shipping it later wouldn't fix the status either.

All 14 `built` ideas joined to `tasks` and `builds`:

| idea | task | build(s) | pr_url | correct state |
|---|---|---|---|---|
| 8, 9, 10, 14, 15, 21, 22 | done | 1 × `unshipped` | none | **unshipped** (in the job's list) |
| **25, 26, 27** | done | 1 × `unshipped` | none | **unshipped**, but *missing from the job's list* (filed after it) |
| **13** | 49 done | **no build row** | – | **built**. It's *wrongly in the job's list*: `tools/suggest_entry.py` and its test are on `main` |
| 12 | 48 done | no build row | – | built (`firmware/selftest/selftest_main.c` is on `main`) |
| 19 | 86 done | #6 `error` **and** #7 `pass` | PR #29 | built. The naive join returns **two rows** |
| 20 | 57 done | #4 `pass` | PR #23 | built |

Totals: `builds` holds 10 `unshipped` (0 with `pr_url`), 5 `pass` (all with `pr_url`, all `merged=1`),
1 `error`, 1 `fail`, 1 `running`. All 10 unshipped builds share the error
`pr create failed: HTTP 401: Requires authentication`. `gh auth status` **still reports an invalid token
today**, so a "Ship" button will keep failing until someone runs `gh auth login`.

Three things follow:
- A hard-coded ID list goes stale. The rule has to be computed from the data.
- Ideas with **no build row** (#12, #13) came from the older pre-pipeline path. Missing build data isn't
  evidence of "unshipped", so leave those ideas `built`.
- Tasks can have **several builds**. Decide from "any build with a PR" first, then fall back to the latest
  build. Don't use a plain join.

## Top pain points / feature requests

1. **"Built" means "delivered" to every consumer, but it isn't.** 10 of 14 `built` ideas have nothing on
   GitHub (table above; `pipeline.py:579`).
2. **There's no way back once the PR is opened.** `reship()` updates `builds` and the task meta but not the
   idea (`pipeline.py:640-652`).
3. **The dashboard can't show the gap.** `ideas.html:35` renders `m.badge(i.status)` with no build data.
   `/ideas` (`web/app.py:641`) never joins `builds`.
4. **Badge collision.** The `on hold` badge already uses the class `b-unshipped` (`ideas.html:29`;
   `style.css:132`), so "unshipped" and "on hold" would look identical.
5. **Schema comments are out of date.** `ideas.status` documents `new|queued|built|dismissed` and
   `builds.status` documents `running|pass|fail|error`. Neither mentions `unshipped` or `pass-with-notes`
   (`state.py:33`, `state.py:47`).
6. **The skill text sets the wrong rule.** `idea-queue-reconcile` says "set each idea that a done task covers
   to `built`". But tasks for unshipped builds are also `done` (`pipeline.py:576`), so following the skill
   recreates the bug.

## How established tools handle it

| Tool | What counts as done | Strength | Weakness for us |
|---|---|---|---|
| Linear GitHub integration ([docs](https://linear.app/docs/github-integration), [integration page](https://linear.app/integrations/github)) | Issue moves In Progress → Done when the linked PR is **merged**. With several PRs it waits for all of them ([changelog 2019-08-25](https://linear.app/changelog/2019-08-25-github-pull-request-improvements)). There's an optional "ready to merge" state ([2023-11-15](https://linear.app/changelog/2023-11-15-github-workflow-updates)) | Done comes from PR state, not from someone ticking a box | Needs a PR to exist, and it can't model "push failed" |
| GitHub Projects built-in workflows ([docs](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations)) | "Pull request merged → Status: Done" is on by default | Zero setup | Same: no state for work that never got a PR |
| Our `ship-gap-audit` skill | Manual SQL join plus `git rev-list main..branch` | Catches it | Manual, after the fact, and the dashboard never shows it |

Both external tools agree on one point: **done comes from the PR, not from the build.** Our extra case is a
finished build whose PR was never created. That needs its own visible state with a clear next step (Ship).

## Recommendations (what we must build)

1. **One pure function that decides delivery, used everywhere.** For example
   `state.idea_delivery(conn, idea) -> "built" | "unshipped" | None`:
   - `built` if any build for `idea.task_id` has a `pr_url` (or `merged=1`)
   - `unshipped` if the latest build (by `id`) is in `BUILT` with no `pr_url`
   - `None` (leave the idea unchanged) if there are no build rows. This is the legacy case, #12 and #13.

   Do this with one aggregate query per task, not a row-multiplying join (#19 has two builds).
2. **Fix the write path.** In `Job.finish()`, set the idea to `built` only when `status in SHIPPED` and a
   `pr_url` exists, and to `unshipped` when `status == "unshipped"`. In `reship()`, on success, set every idea
   whose `task_id == b.task_id` to `built`. Update the schema comments.
3. **One-time reconcile of existing rows.** Use a factory CLI command or the reconcile step, not a SQL
   migration with fixed IDs. Run against today's DB it must move exactly **8, 9, 10, 14, 15, 21, 22, 25, 26,
   27** to `unshipped` and leave 12, 13, 19 and 20 as `built`. It must be idempotent, so a second run changes 0
   rows. Rewrite `skills/idea-queue-reconcile/SKILL.md` to the new rule.
4. **Dashboard.** On `/ideas`, show `unshipped` with a link to the build page that has the Ship button, and
   sort it with the "needs action" rows. Give `on hold` its own badge class so the two states look different.
   Make sure `unshipped` never counts as `new` for auto-build. Today's `status="new"` filters already
   guarantee this; lock it in with a test.
5. **Tests in the format CI runs.** CI runs `python -m unittest discover -s tests`
   (`.github/workflows/factory.yml:20`), so write `unittest.TestCase` classes in `tests/`. pytest also runs
   these, which satisfies the job's "test with pytest". Use a temporary SQLite file through
   `state.open_db(path)` seeded with:
   - one shipped build (`pass` + `pr_url`) → its idea is `built`
   - one unshipped build → `unshipped`
   - **plus** one idea with no build → unchanged
   - one task with an `error` build followed by a `pass` + PR → `built`, one row
   - a `reship()` success with a stubbed `exec` → the idea flips to `built`

   Also add a web test that `/ideas` renders the `unshipped` badge.
6. **State the blocker in the PR.** The labels will be correct, but nothing ships until `gh auth login` is
   fixed (the token is invalid right now). Separately, `tasks.status` is also `done` for unshipped builds
   (`pipeline.py:576`). That's out of scope; flag it for Atlas.

## Sources

- Live `factory.db` queries and the code references above (this worktree, 2026-12-19)
- [Linear: GitHub integration docs](https://linear.app/docs/github-integration)
- [Linear: GitHub integration page](https://linear.app/integrations/github)
- [Linear changelog 2019-08-25: PR improvements](https://linear.app/changelog/2019-08-25-github-pull-request-improvements)
- [Linear changelog 2023-11-15: GitHub workflow updates](https://linear.app/changelog/2023-11-15-github-workflow-updates)
- [GitHub Docs: Using the built-in automations](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations)
