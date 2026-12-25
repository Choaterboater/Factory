PASS

# TESTS: registry-audit (Sentinel, 2026-12-25)

Ran on Windows in `.venv` (Python 3.12) after `python -m pip install -e ".[dev]"`.

- Build: `python -m ruff check .` → `All checks passed!`; `python -m compileall -q src` → exit 0.
- Tests: `python -m pytest -q` → `49 passed in 3.52s`. That is the builder's 27 plus 22 in the new
  `tests/test_acceptance.py`, which runs the installed `registry-audit` console script in a subprocess
  wherever a criterion is about the CLI.
- Mutation check: I changed the grouping comparison `<= gap_s` to `< gap_s` in `core.py`, and 8 acceptance
  tests failed. Then I put the original back (sha256 matches the saved copy).
- Separate check: `test_extra_independent_chain_count` groups the snapshot again without using the
  package's code and gets 17 groups / 61 repos.

| # | Criterion | Result | Test(s) |
|---|-----------|--------|---------|
| 1 | ruff + compileall exit 0 | PASS | `test_ac1_ruff_and_compileall` |
| 2 | pytest exits 0, ≥ 12 tests, no reads of the live/root registry or the network | PASS (49 tests; grep is clean) | `test_ac2_test_count_and_no_live_registry` |
| 3 | Snapshot `--json`: summary 17/61/12/3/1/1/4, rows 691, skipped 0, gap 5 | PASS | `test_ac3_snapshot_json_summary` |
| 4 | Exactly the 4 (kind, keep, drop) duplicates | PASS | `test_ac4_snapshot_duplicates_exact` |
| 5 | burst = xuejiy666-ai pair + `same-owner-burst`; 13-repo farm span 22; Flux trio farm size 3 span 6; tallyforge/clearspan weak | PASS | `test_ac5_named_groups` |
| 6 | Text header line exactly right, followed by ≥ 21 lines | PASS (22 lines in total) | `test_ac6_text_output` |
| 7 | `--gap 0` → 16/34, `--gap 10` → 20/72 | PASS | `test_ac7_gap[0-16-34]`, `[10-20-72]` |
| 8 | Sample summary 5/18/2/1/1/1/2, innocent pair absent | PASS (also checked: the 20 sample rows match the snapshot exactly) | `test_ac8_sample` |
| 9 | Snapshot sha256, mtime and size unchanged by runs 3–7; `audit()` doesn't change its input | PASS | `test_ac9_read_only` |
| 10 | missing file, `not json`, `[1, 2]`, `--gap -1` → exit 2, message on stderr, nothing on stdout | PASS | `test_ac10_usage_errors[*]` |
| 11 | 4 bad rows + 2 good rows → skipped 4, rows 6 | PASS | `test_ac11_skipping` |
| 12 | Default `./registry.json` in a temp working dir → sample summary | PASS | `test_ac12_default_path` |
| 13 | `python -m registry_audit check` prints the same header as the console script | PASS | `test_ac13_python_m` |
| 14 | `--help` lists `check` but not greet/report; `test_cli.py` has no greet/file_report | PASS (see note) | `test_ac14_help` |
| 15 | Description is a complete sentence in all 4 places; no `different own` leftovers | PASS | `test_ac15_description_fixed` |
| 16 | `dependencies = []`; only stdlib imports in `src/` | PASS | `test_ac16_stdlib_only` |
| 17 | README covers `check`, the JSON fields, exit codes, keep/drop, and the 680-row / 16-group / 3-duplicate note | PASS | `test_ac17_readme` |
| CI | GitHub Actions matrix (ubuntu + windows) | SKIPPED: needs a push/PR. The workflow file is still unchanged from the scaffold (install/ruff/pytest/`--version`). | — |

Note on 14: `tests/test_cli.py:94` contains `assert "greet" not in out`. That line is the builder's
negative check of the help text, not a leftover template test. Read literally, "no longer references
greet" would fail on it, but I judged it as meeting the intent of the criterion. My test allows only that
exact negative-assertion form. It still fails on any import, call or subcommand that uses `greet`.

Smoke runs (not pass/fail criteria):
- Worktree `registry.json` (680 rows): `16 groups / 59 repos: 12 farm, 2 transfer, 1 rename, 1 burst`,
  which matches the README.
- Live `D:/factory/registry.json`: `17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst`.

## For the next step (review / ship)
- The whole project folder and `.github/workflows/internal-registry-audit.yml` are **untracked**
  (`git diff origin/main...HEAD` is empty). The shipper must commit `projects/internal/registry-audit/`
  and the workflow file. `.gitignore` already excludes `.venv/`, `.pytest_cache/` and `.ruff_cache/`.
- `tests/test_acceptance.py` is new and should be committed with the project.
