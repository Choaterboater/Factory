PASS

# Review: mark ideas "built, not shipped"

Reviewed by Sentinel on 2026-12-19 against SPEC.md, from the worktree root. The code was not changed.
Scope: the uncommitted diff in `factory/state.py`, `factory/pipeline.py`, `factory/cli.py`, `factory/web/app.py`,
`factory/web/templates/ideas.html`, `factory/web/static/style.css`, `skills/idea-queue-reconcile/SKILL.md`, and the
new `tests/test_idea_delivery.py` / `tests/test_idea_delivery_qa.py`.

## What I checked myself

- `python -m unittest discover -s tests`: Ran 184 tests, OK (skipped=1). `python -m pytest tests -q`: 183 passed,
  1 skipped.
- Criterion 13 on a temp copy of `D:\factory\factory.db`: exactly #8, 9, 10, 14, 15, 21, 22, 25, 26, 27 go
  `built -> unshipped`, `10 ideas changed`; second run `0 ideas changed`. #12, #13, #19, #20 stay `built`. The live
  DB's md5 is `8b21366b…` before and after (not touched).
- Criterion 15: the grep finds nothing (exit 1, run in Bash).
- `state.idea_delivery()` (`factory/state.py:220`) follows rules 1–4 in order with one query per task, ordered by
  `id DESC`; the first row with a PR or `merged` is the highest such build, so #19 gives one result (build 7).
  `pipeline.SHIPPED`/`BUILT` now reuse `state.SHIPPED`/`state.FINISHED`, so there is one definition and `state`
  does not import `pipeline`.
- `Job.finish()` (`factory/pipeline.py:578`): `update_build` writes `pr_url` before `idea_delivery()` reads it, so
  the new build is seen. A failed build gives `None` → `queued`, as before. A failed rebuild of a task that already
  had a PR keeps the idea `built`, which is right.
- `reship()` (`factory/pipeline.py:642`): ideas move to `built` only on the success path and only from
  `built`/`unshipped`; the failure path returns before it.
- Other readers of `ideas.status`: the daemon pickers (`daemon.py:388`, `:416`) select only `status="new"`, so
  `unshipped` is never picked up. No other code compares an idea to `"built"`.
- Dashboard: `build_id` is computed only for `built`/`unshipped` rows, the sort tier is new → unshipped → rest,
  the held badge uses `b-hold` (`var(--thinking)`), which differs from `b-unshipped` (`var(--working)`).
- SKILL.md names `unshipped`, `pr_url`/merged and `factory ideas --reconcile`, no longer says a done task alone
  makes an idea `built`, and keeps the dismiss and hold sentences.
- Project folder: no React/Hono code added (criterion 16).

## Problems

None.

## Later

- `factory/pipeline.py:643`: `reship()` updates ideas with inline SQL instead of `state.update_idea()` /
  `idea_delivery()`. It matches the spec, but a small `state` helper would keep all idea writes in one module.
- `factory/web/app.py:652`: `idea_delivery()` runs one query per built/unshipped idea on every `/ideas` load. Fine
  at ~30 ideas; a single grouped query would be needed only if the table grows into the thousands.
- `factory/web/templates/ideas.html:40`: an `unshipped` idea has no action buttons in the last column (the Ship
  link sits in the status column). Not asked for; a Ship button there would be a nicer affordance.
- The project CI workflow `.github/workflows/internal-mark-ideas-built-not.yml` only builds the untouched scaffold.
  The real tests run under `factory.yml`; check that workflow is green on the PR before merging.

## For the next step (ship / operator)

- Do not run `factory ideas --reconcile` on the live DB until after merge; then run it once (expect the 10 ideas
  above).
- Blocker outside this job: `gh` auth is invalid (all 10 unshipped builds failed with HTTP 401). Labels will be
  right, but Ship buttons won't work until `gh auth login`. Put this in the PR body.
- `tasks.status` stays `done` for unshipped builds; flagged for Atlas, out of scope.
