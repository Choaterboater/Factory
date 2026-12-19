PASS

# TESTS: catch the HTML star-farm wave (spam score, part 2)

Sentinel, 2026-12-19. Checked against SPEC.md Part 2, not against the README or the builder's tests. Everything ran
offline on this machine. App code was not changed. One test module was added:
`tests/test_wave_sentinel.py` (31 tests).

## Commands run

| Command | Where | Result |
|---|---|---|
| `python -m pip install -e ".[dev]"` (.venv) | this folder | exit 0 (GATES.md) |
| `python -m ruff check .` | this folder | `All checks passed!` |
| `python -m pytest -q` | this folder | `119 passed, 1 warning` (88 before + 31 new; the warning is Starlette's httpx deprecation) |
| `python -m unittest discover -s tests` (system Python 3.14) | repo root | `Ran 152 tests … OK (skipped=1)` |

## What I did beyond the builder's `tests/test_wave.py`

- **Fixture audit (one-off script):** all 21 rows of `registry_wave.json` were compared field by field against
  `D:\factory\registry.json`. Every field matches except the table's edits. created/language/stars match the table,
  every row has `periods: ["daily"]`, `forks` is present on exactly the 6 rows the table names, and `size_kb` is 299/7/7
  where the table says so. No live star count has drifted from the table.
- **Reference model:** `spam_clusters`, `dup_descriptions` and the `no-forks`/`tiny-no-forks` rules were rewritten
  from the spec text alone. On 5,000 seeded random registries (mixed owner case, `None`/missing/empty language and
  stars, empty `created_at`, 39/40/60-char descriptions, forks and size_kb at the boundaries), the reference and the
  real code agree. The reference also reproduces the Fixture 2 cluster and dup columns.
- **Mutation run:** 14 single-operator bugs were planted in `factory/scanner.py` (backed up with `cp`, and restored
  byte-identical, confirmed by sha256). The new module catches all 14. The builder's `test_wave.py` misses 3: dropping
  `.lower()` on cluster owners, dropping `.lower()` on dup owners, and `if repo.get("forks_count")` instead of
  `"forks_count" in repo`. The last one would silently drop `forks: 0`, the wave's own signature. It is now covered.
- **Live smoke (on a temp copy, not the real file):** `score_registry` on the 530-row live registry flags 136 rows,
  the figure the spec gives. All 14 HTML rows from 2026-12-18 at 133★ are flagged. `morluto/rea` 1 (`velocity`),
  `LaurieWired/GhidraMCP` 0, `huami1314/Facet` 0 and `anomalyco/tear` 0 are unchanged.

## Acceptance criteria

| AC | Result | Evidence |
|---:|---|---|
| 1 | PASS | Install, ruff and pytest are green. Every Part 1 test passes. `git diff tests/test_spam_score.py` touches only `test_constants`. |
| 2 | PASS | Root suite: 152 tests OK (1 skipped) with system Python. |
| 3 | PASS | `test_spam_score.test_constants` checks the 14 slugs in order, weights 2/1/2, and constants 50/3/2/60/40/2/100. |
| 4 | PASS | `test_wave_alone_matches_table`: 21 rows changed, then 0 on the second run, and the exact table. |
| 5 | PASS | `test_sample_and_wave_together`, plus `test_union_is_order_independent` (both merge orders give EXPECTED and WAVE_EXPECTED). |
| 6 | PASS | `test_html_wave_needs_three_owners` (arma4-radar gives 1 `["no-forks"]`, ai-video-generator gives 0). With ai-video at 137★, it loses the cluster and the other 4 keep it, both through `spam_clusters` and scored end to end (`test_ai_video_at_137_others_keep_cluster`). |
| 7 | PASS | `test_band_and_floor` (`[100,101,103]` clusters, `[100,101,104]` doesn't, `[49]*3` doesn't, `[50]*3` does, and 133/136/137). One owner and two owners don't cluster. No `created_at` never clusters. Owner case is folded (`Foo`/`foo`/`FOO` is one owner). Random comparison against the reference passes. |
| 8 | PASS | `HTML`/`Python`/`""` don't cluster. `""`/`None`/missing form one cluster. |
| 9 | PASS | The Lossless pair fires, and re-keyed to one owner it doesn't. 39 chars don't fire, 40 do. Empty and missing descriptions don't fire. Case and whitespace are folded. Only the first 60 chars count. The owner check is case-insensitive. |
| 10 | PASS | `test_no_forks_boundaries`: 100/0 fires, 99/0 doesn't, 1000/10 doesn't, 1001/10 does, no `forks` key fires neither rule, size 49 adds `tiny-no-forks`, and 50 or missing doesn't. Random comparison against the reference passes. |
| 11 | PASS | `anomalyco/blood` with `forks: 33` gives `(3, ["no-language", "tiny-size"])`. |
| 12 | PASS | `forks_count: 7`/`homepage` stored. No `forks_count` stores no `forks`. A stored `forks: 5` is kept. `homepage: None` and a missing homepage are stored as `""`. A later `forks_count: 7` refreshes a stored 5. `forks_count: 0` is stored as 0. |
| 13 | PASS | Every one of the 21 wave rows is unchanged after `spam_check(..., cluster=True, dup=True)` and after `spam_check(name, entry)`. |
| 14 | PASS | On 2026-12-18: no new idea at all (not just no `trending` one), and one event `Scout skipped 8 spam-flagged repo(s): …`. On 2026-12-19: 5. |
| 15 | PASS | `factory list` prints exactly the 11 clean rows, and its last line is `hidden: 10 flagged as spam (factory list --all to show)`. `--spam` shows the 10 flagged rows and `--all` shows all 21. |
| 16 | PASS | Part 1 `test_scanner_spam_cli.test_stdlib_only` (AST import check on `factory/scanner.py`) passes. |

No criterion was SKIPPED. None needs CI, a PR or hardware.

## Notes for the next step (review / ship)

- **Nothing is committed yet.** Spec Feature 5 / Task 6 says Part 1's root files (`factory/scanner.py`,
  `factory/daemon.py`, `tests/test_scanner.py`, `skills/trending-spam-filter/SKILL.md`) and Part 2 go into this
  build's commit. HEAD `2d21047` contains only the project folder. Also add the untracked
  `tests/fixtures/registry_wave.json`, `tests/test_wave.py` and `tests/test_wave_sentinel.py`.
- `git diff` warns that CRLF will be replaced by LF in `factory/*.py`, `tests/test_scanner.py` and several project
  files. Check the staged diff isn't a whole-file rewrite.
- Later (not a failure): `merge()` does `int(repo["forks_count"])`, so an API object with `"forks_count": null`
  would raise. GitHub always sends an int, so this can't happen today.
