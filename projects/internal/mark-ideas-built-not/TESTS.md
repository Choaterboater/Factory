PASS

# Tests: mark ideas "built, not shipped"

Tested by Sentinel on 2026-12-19, against SPEC.md, from the worktree root
`D:\factory\worktrees\internal-mark-ideas-built-not`. The app code was not changed.

New QA test file: `tests/test_idea_delivery_qa.py` (15 tests, separate from the builder's
`tests/test_idea_delivery.py`). It includes a Hypothesis reference model of rules 1–4 that runs 300 random
build histories with random idea statuses and compares `idea_delivery()` and `reconcile_ideas()` against it.
It is skipped when `hypothesis` is missing, because CI installs only `.[dev]`.

## Build and gates

- `npm run build`: exit 0. `npm test`: 7/7 pass (scaffold only; GATES.md agrees).
- `python -m unittest discover -s tests`: **Ran 184 tests, OK (skipped=1)**
- `python -m pytest tests -q`: **183 passed, 1 skipped, 18 subtests passed**

## Criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | unittest passes, ≥160 tests | PASS | 184 tests, OK, 1 skipped |
| 2 | pytest passes; `tests/test_idea_delivery.py` collects and passes | PASS | 183 passed; builder file 17 passed |
| 3 | one shipped + one unshipped build → exactly `[(second, "built", "unshipped")]` | PASS | `Criterion3To7.test_c3_*` + builder test |
| 4 | idea with no builds stays `built`, `(None, None)` | PASS | also `task_id NULL` |
| 5 | error→pass+PR = built/pass id; merged only = built; latest pass no PR = unshipped; only error = None | PASS | plus "highest of several PR builds" and the reference model |
| 6 | second `reconcile_ideas()` returns `[]` | PASS | checked in the c3 test and in every model example |
| 7 | new/queued/dismissed ideas untouched | PASS | |
| 8 | `reship()` with a stubbed exec: success → built, error → stays unshipped | PASS | the failure case is checked for both `git push` and `gh pr` refusals; a `queued` idea on the same task is not moved |
| 9 | `Job.finish()`: pass+401 → unshipped, pass+pr_url → built, fail → queued | PASS | also pass-with-notes+401, `skipped`, `error` |
| 10 | daemon picker starts no build for an `unshipped` idea | PASS | `atlas_job` → "no ideas"; Scout's research picker (`daemon.py:388`) also skips it |
| 11 | `/ideas` 200, `b-unshipped`, `href="/builds/<id>"`, unshipped before built, held → `b-hold` | PASS | the full order is new → held new → unshipped → built/queued |
| 12 | `.b-hold` defined with a colour that differs from `.b-unshipped` | PASS | `var(--thinking)` vs `var(--working)` |
| 13 | CLI on a copy of the live DB | PASS | output below; the live DB's md5 is unchanged before and after (`8b21366b…`) |
| 14 | SKILL.md: no "done task ⇒ built"; names `unshipped`, `pr_url`/merged, `factory ideas --reconcile` | PASS | dismiss and hold sentences kept |
| 15 | `grep -n 'status="built" if status in BUILT' factory/pipeline.py` finds nothing | PASS | grep exit 1 (Bash tool) |
| 16 | no React/Hono code added under the project folder | PASS | diffed against `templates/web-react-vite`: only `{{project_name}}`/`{{project_title}}` substitutions. README.md was rewritten to point at the root changes, which counts as notes |

Criterion 13 output (copy at `$TEMP`, `FACTORY_DB` unset afterwards):

```
#8 built -> unshipped
#9 built -> unshipped
#10 built -> unshipped
#14 built -> unshipped
#15 built -> unshipped
#21 built -> unshipped
#22 built -> unshipped
#25 built -> unshipped
#26 built -> unshipped
#27 built -> unshipped
10 ideas changed
--- second run
0 ideas changed
```
On the copy, ideas 12, 13, 19 and 20 stay `built`. The live DB still has 0 `unshipped` ideas, so it was not touched.

## Planted-bug check (files restored from `cp` backups; `git diff --stat` matches the original)

Each of these 9 planted bugs makes at least one QA test fail: ignoring `merged`; not stripping `pr_url`; using the lowest-id
build (`ORDER BY id` ascending); writing a `None` status; reconciling every non-dismissed idea; `reship`
updating ideas of any status; `reship` not updating ideas; removing the unshipped sort tier.

## Notes for the review step

- **Weak builder test:** `DashboardTest.test_ideas_page_shows_unshipped_with_a_ship_link` in
  `tests/test_idea_delivery.py` still passes when the unshipped sort tier is removed. Its comment says the
  built idea "used to sort above", but the old order was `-id` among handled ideas, so the later-filed
  unshipped idea came first anyway. The QA test `test_c11_*` files the built idea last and catches this.
  This is a gap in the test only, not a bug in the code.
- `Job.finish()` now gives `built` (not `queued`) when an earlier build of the same task had a PR and the
  new one fails. This follows the spec ("set the idea to the `idea_delivery()` status"), but it differs
  from the old behaviour.
- The `.github/workflows/internal-mark-ideas-built-not.yml` workflow only builds the unused scaffold. The real
  tests run in `factory.yml` (`python -m unittest discover -s tests`). SKIPPED here: CI runs on the PR.
- Operator step after merge: `factory ideas --reconcile` on the live DB. `gh auth` is still invalid (HTTP 401).
