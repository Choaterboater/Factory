PASS

# REVIEW: spam score built into the scanner

Sentinel, 2026-12-19. Reviewed the uncommitted diff in `factory/scanner.py`, `factory/daemon.py`,
`tests/test_scanner.py` and `skills/trending-spam-filter/SKILL.md`, plus this folder's tests, against SPEC.md.

## Gates (re-run for this review)

| Command | Where | Result |
|---|---|---|
| `python -m ruff check .` (.venv) | this folder | `All checks passed!` |
| `python -m pytest -q` (.venv) | this folder | `53 passed, 1 warning` (Starlette/httpx deprecation from the template) |
| `python -m unittest discover -s tests` (system Python) | repo root | `Ran 152 tests … OK (skipped=1)` |

## What I checked

- **Feature 1.** `spam_check` follows the rule table exactly: the same regexes and thresholds, `owner`, `repo` and
  `nm` built as specified, `unsafe-keyword` on `key + description`, and `legacy-bait` calling the unchanged
  `spammy()`. Reasons come out in `SPAM_WEIGHTS` order, and the function only reads `entry`. `score_registry` finds
  clusters in one pass, writes both fields on every row and counts only rows that changed. `None`
  `stars`/`stars_per_day`/`description` are handled.
- **Feature 2.** `trending()` keeps only the structural drops. `merge()` stores `size_kb` as an int and leaves
  `size_mb` alone. `cmd_scan` and `cmd_add` score the registry before `save`.
- **Feature 3.** `cmd_list` scores first and saves only on change. `spam == a.spam` gives unflagged rows by
  default and flagged rows with `--spam`, and `--all` shows everything. The `hidden:` line appears only in the
  default view. The format string matches the spec character for character, and argparse makes `--spam` and
  `--all` mutually exclusive.
- **Feature 4.** `scout_job(today=...)` re-scores the registry, filters on the daily window and `SPAM_FLAG`, and
  skips repos that already have an idea of any status (`state.list_ideas` with no status filter returns every
  row). It files the top 5 by `stars_per_day` with `url=e.get("url")` plus the score meta, and writes one skip
  event that lists at most 5 repos. All of it sits inside the existing `try`, so a failed scan still only logs a
  warning.
- **Feature 5.** `cmd_build` skips flagged rows before any clone or size check, and skipped rows don't count
  toward `--max`. `report()` uses `flagged()`, which treats a missing score as 0. The header total still counts
  every row, and the line ends with `· N hidden as spam`.
- **AC 21.** Neither file adds a new import.
- **Callers.** The only caller of `trending()` is `cmd_scan`, which now scores the result. Nothing else depends on
  `spammy()` dropping rows.

Every acceptance criterion has a real test behind it (see TESTS.md). I found no faked or skipped criterion, and no
crash on input the spec says it must handle.

## Later

- `cmd_report` uses whatever scores are stored. If the rules change
  and no `scan`/`list`/`build` runs before `report`, the catalog uses the old scores. Calling
  `score_registry(reg)` in `cmd_report` would close this.
- `refusal` in the unsafe list carries weight 3, so it flags on its own. That fits the spec, but a legitimate
  "LLM refusal evaluation" repo would be flagged. Watch `factory list --spam` for this case.
- In `cmd_build`, the `--max-mb` size skip still counts toward `--max` (unchanged behaviour). Only the spam skip
  is exempt.
- The skip event uses `agent=a.slug`, while the scan-failure event a few lines below uses `agent="scout"`. Pick
  one.
- The `factory serve` dashboard has no spam column or filter (out of scope per SPEC).
- Hygiene before commit: `factory/*.py` and `tests/test_scanner.py` show CRLF warnings in the working copy. Make
  sure the commit doesn't rewrite whole files' line endings.

## For the next step

Nothing to fix. Commit the root changes together with this folder and the untracked
`.github/workflows/internal-spam-filter-into-scanner.yml`, then open the PR. CI runs the same three gates.
