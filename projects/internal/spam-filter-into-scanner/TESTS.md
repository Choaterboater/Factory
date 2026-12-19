PASS

# TESTS: spam score built into the scanner

Sentinel, 2026-12-19. Checked against SPEC.md, not the README. Everything ran offline on this machine.

## Commands run

| Command | Where | Result |
|---|---|---|
| `python -m pip install -e ".[dev]"` (.venv) | this folder | exit 0 |
| `python -m ruff check .` | this folder | `All checks passed!` |
| `python -m pytest -q` | this folder | `53 passed, 1 warning` (the warning is Starlette's httpx deprecation, from the template) |
| `python -m unittest discover -s tests` (system Python 3.14) | repo root | `Ran 152 tests … OK (skipped=1)` |

Note: under this folder's `.venv`, the root suite gives 3 import errors (`test_collab`, `test_flash`:
`No module named 'jinja2'`). That venv only has this project's deps. The errors come from the environment, not
from this change, and the root suite is green under the interpreter the factory runs with.

## Acceptance criteria

| # | Criterion | Result | Test(s) |
|---:|---|---|---|
| 1 | install / ruff / pytest green; `test_api.py` untouched and passing | PASS | gates above; `tests/test_api.py` |
| 2 | Root suite green; the two root trending tests rewritten; `spammy()` unchanged | PASS | root `tests/test_scanner.py::test_trending_drops_bait_forks_archived`, `test_spam_filters_bait_patterns` |
| 3 | Fixture scores match the table exactly; returns 19, then 0 | PASS | `test_spam_score.py::test_fixture_scores_match_spec` |
| 4 | score = sum of weights; reasons in order, no duplicates | PASS | `test_score_is_sum_of_weights_in_order`, `test_constants` |
| 5 | `spam_check` is pure and never calls `gh_get` | PASS | `test_spam_check_is_pure` |
| 6 | Clusters: 2 left → 1; 4 → 3; a `Python` twin stays clean | PASS | `test_cluster_needs_three`, `test_cluster_ignores_rows_with_language`, `test_cluster_of_exactly_three` (added) |
| 7 | `tiny-size` needs `size_kb`; bounds 49/1001 fire, 50 and 1000 don't | PASS | `test_tiny_size_needs_size_kb`, `test_tiny_size_bounds` |
| 8 | Clean descriptions stay clean under another name (Unlimited, Wallet, free-ai-apis) | PASS | `test_clean_descriptions_stay_clean_under_another_name` |
| 9 | `trending()` keeps the bait, drops `.github`/fork/archived | PASS | `test_scanner_spam_cli.py::test_trending_keeps_bait_drops_structural` |
| 10 | `merge()` stores int `size_kb`; `size_mb` unchanged | PASS | `test_merge_stores_size_kb` |
| 11 | `cmd_scan` scores every row, flags the stale row as `legacy-bait`, stores the bait | PASS | `test_scan_scores_every_row_and_keeps_bait` |
| 12 | Re-score after a rule change → 3, `["unsafe-keyword"]`, returns 1 | PASS | `test_rescore_after_rule_change` |
| 13 | `list` default/`--spam`/`--all`, hidden line, `--spam --all` exits 2 | PASS | `test_list_hides_spam_by_default`, `test_list_spam_shows_reasons`, `test_list_all`, `test_list_spam_and_all_conflict` |
| 14 | Exact `morluto/rea` row format | PASS | `test_list_row_format` |
| 15 | `list` saves once over two calls | PASS | `test_list_saves_only_when_scores_change` |
| 16 | Scout files only `huami1314/Facet`; skip event says 5 (GTA6 ×4 + blood); without `size_kb` blood is filed and the event says 4 | PASS | `test_scout_queue.py::test_queue_files_only_clean_fresh_rows`, `test_blood_without_size_is_filed` |
| 17 | Dedupe by repo (dismissed idea), second same-day run files 0 | PASS | `test_dedupe_by_repo_any_status`, `test_second_run_same_day_files_nothing` |
| 18 | Idea meta has `repo`, `url` (= row url, non-empty), `spam_score`, `spam_reasons` | PASS | `test_meta_has_url_and_score` |
| 19 | `build` never clones flagged rows, prints the exact skip line; `--include-spam` clones; skipped rows don't count toward `--max` | PASS | `test_build_skips_spam_before_clone`, `test_build_skipped_rows_do_not_count_toward_max`, `test_build_include_spam_clones_flagged` |
| 20 | `report()` hides flagged rows, lists the 8 clean ones, header ends `· 11 hidden as spam`; unscored rows OK | PASS | `test_report_hides_spam`, `test_report_tolerates_unscored_rows` |
| 21 | `scanner.py`/`daemon.py` are stdlib + `factory` only (ast) | PASS | `test_stdlib_only[scanner.py]`, `test_stdlib_only[daemon.py]` |

## Extra checks beyond the criteria

- **Fixture is verbatim.** All 19 rows of `tests/fixtures/registry_sample.json` equal the same keys in
  `D:\factory\registry.json` field for field, except for the two allowed `size_kb` edits (`anomalyco/blood`: 4,
  `LaurieWired/GhidraMCP`: 414).
- **Bad input.** `spam_check` given `{}`, all-`None` fields (`description`, `language`, `stars`,
  `stars_per_day`), a key with no `/`, and `size_kb` with no `stars` scores without raising. `score_registry` also
  handles `stars=None, created_at=None`.
- **Live smoke run** (a copy of the live registry in a temporary `FACTORY_HOME`; the live file was not touched):
  `factory list` ends with `hidden: 103 flagged as spam …`, which matches SPEC's measured 103/505. `--spam` prints
  103 rows, and `--spam --all` exits 2.
- **Mutation run.** I planted 16 bugs in a copy of `factory/`. Before my additions, 5 survived: flag threshold
  `>=`→`>`, cluster min `>=`→`>`, velocity `>`→`>=`, `\b` dropped from the free-api regex, and `unsafe-keyword`
  searching only the description (not the key). The fixture has no row that scores exactly 2 and no cluster of
  exactly 3, so the spec's tests could not see these. I added 5 boundary tests to `tests/test_spam_score.py`
  (`test_cluster_of_exactly_three`, `test_score_of_exactly_flag_is_flagged`, `test_velocity_bound`,
  `test_free_api_word_boundary`, `test_unsafe_keyword_matches_the_key`). All 16 mutants are now caught. The other
  11 (dedupe dropped, `--include-spam` ignored, `changed` always counted, header count dropped, `html_url` back,
  window dropped, skips counted toward `--max`, `spammy()` back in `trending`, unconditional save in `list`,
  no scoring in `scan`, tiny `<`→`<=`) were already caught.

No app code was changed. The only edit is the test additions above.
