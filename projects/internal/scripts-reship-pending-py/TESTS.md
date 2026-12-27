PASS

# Tests: scripts-reship-pending-py (Sentinel, 2026-12-27)

Run with the project's own `.venv/Scripts/python.exe` on Windows 11, git 2.55.

- `python -m ruff check .` → `All checks passed!`
- `python -m compileall -q src scripts` → exit 0
- `python -m pytest -q -rs` → `39 passed in 22.00s`, 0 skipped (24 from the builder plus 15 that Sentinel added in
  `tests/test_acceptance.py`)

## Criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | ruff + compileall | PASS | commands above; `test_acceptance.py::test_c1_ruff_clean`, `test_c1_compileall_src_and_scripts` |
| 2 | pytest ≥ 14 passing, none skipped | PASS | 39 passed, 0 skipped (`-rs` prints no skips) |
| 3 | `--help` lists `reship` only; no `def greet`/`def file_report` | PASS | `usage: scripts-reship-pending-py [-h] [--version] {reship} ...`; grep prints nothing; `test_help_lists_reship_only`, `test_c3_console_script_help_lists_reship_only`, `test_c3_no_demo_functions_left` |
| 4 | `reship --help` shows all 7 options | PASS | `--base --db --dry-run --json --no-fetch --repo --timeout`; `test_reship_help_lists_options` |
| 5 | `dependencies = []`, no `import factory` | PASS | `test_c5_no_runtime_dependencies`, `test_c5_never_imports_factory`; grep prints nothing |
| 6 | Auth gate | PASS | `test_auth_gate_logged_out`, plus `test_c6_no_git_call_after_failed_gate` (no `git fetch` after the gate, even without `--no-fetch`) and `test_c6_any_nonzero_gh_code_fails_gate` (exit 4 also blocks) |
| 7 | gh missing | PASS | `test_gh_missing` |
| 8 | DB missing → exit 2, file not created | PASS | `test_db_missing`, `test_c8_db_missing_also_in_dry_run` |
| 9 | Newest per branch | PASS | `test_newest_per_branch` (log exactly `9`, 3 and 5 `superseded by #9`, build 2 absent) |
| 10 | Snapshot plan + fixture sha256 + `.gitattributes` | PASS | `test_snapshot_plan_dry_run`, `test_c10_gitattributes_keeps_fixture_lf`; `sha256sum` matches `bceccb50…5fe` |
| 11 | 0 ahead → skipped | PASS | `test_zero_ahead_skipped`, `test_c11_zero_ahead_table_and_json_ahead_is_int` |
| 12 | Stop at first 401 | PASS | `test_stop_at_first_401`, `test_c12_401_in_stderr_only_also_stops` (marker only on stderr), `test_c12_auth_markers_are_the_spec_constant` |
| 13 | Other failure continues | PASS | `test_other_failure_continues` |
| 14 | Build id 401 is not a 401 | PASS | `test_build_id_401_is_not_auth_failure` |
| 15 | Child gets temp DB; DB bytes unchanged | PASS | `test_child_gets_temp_db_and_db_unchanged` |
| 16 | Table output | PASS | `test_table_output` |
| 17 | Base fallback + fetch warning | PASS | `test_base_fallback_and_fetch_warning` |
| 18 | Branch not found | PASS | `test_branch_not_found_continues` |
| 19 | Timeout | PASS | `test_timeout_continues` (`timeout after 1s`, next build shipped) |
| 20 | Wrapper works without install | PASS | `test_wrapper_runs_without_install`, plus `test_c20_wrapper_works_with_site_packages_disabled` (runs under `python -S`, so the editable install can't be what makes the import work) and `test_c20_wrapper_runs_reship_subcommand` |
| 21 | Break-it check | PASS | table below |
| 22 | Live dry-run, read-only | PASS | below |

## Break-it check (criterion 21, Sentinel's own run)

Each mutation was applied by script, the full suite run, and the file restored (`cmp` against a backup confirmed
the restore; the suite was green again afterwards with 39 passed).

| Mutation | Failing tests |
|---|---|
| (a) `stopped = True` → `False` (no stop after the 401) | `test_cli.py::test_stop_at_first_401`, `test_acceptance.py::test_c12_401_in_stderr_only_also_stops` |
| (b) `ahead == 0` → `ahead < 0` | `test_cli.py::test_zero_ahead_skipped`, `test_cli.py::test_table_output`, `test_acceptance.py::test_c11_zero_ahead_table_and_json_ahead_is_int` |
| (c) `build_id > newest[branch]` → `<` (keeps min id) | `test_core.py::test_plan_builds_newest_per_branch`, `test_cli.py::test_newest_per_branch`, `test_cli.py::test_snapshot_plan_dry_run`, `test_cli.py::test_table_output` |
| (d) `gh auth status` return-code check → `if False:` | `test_cli.py::test_auth_gate_logged_out`, `test_acceptance.py::test_c6_no_git_call_after_failed_gate`, `test_acceptance.py::test_c6_any_nonzero_gh_code_fails_gate` |

## Live dry-run (criterion 22)

`scripts-reship-pending-py reship --repo D:\factory --dry-run --no-fetch --base origin/main` → exit 0, 25 row lines,
superseded #14 (by #16), #17 (by #28), #26 (by #29); no branch at 0 ahead or missing. Last line:

```
would ship 22, skipped 0, failed 0, superseded 3
```

`D:\factory\factory.db` mtime 1798382157 before and after.

## Other checks

- `load_unshipped` opens DB paths that contain a space, `#` or `%20` correctly in `?mode=ro` URI mode.
- `git check-ignore` shows nothing ignored under `scripts/`, `src/`, `tests/` or `tests/fixtures/`. Only caches,
  `.venv/` and `research/` are ignored.

## Notes for review / later (do not fail the build)

- The job text says "20 builds"; the live DB gives 22 planned (25 unshipped minus 3 superseded). The SPEC states
  22, and the live run confirms it.
- `git fetch origin` and `gh auth status` run with no timeout. A credential prompt or a hung network call would
  block the run before any ship happens. Consider a short timeout on both.
- `test_c3_console_script_help_lists_reship_only` looks for the console script next to `sys.executable`. That
  holds in a venv; on CI's Windows runner (no venv) it is skipped. Criterion 3 is still covered there by
  `test_help_lists_reship_only`.
- CI (Linux + Windows matrix) can't be checked from here: SKIPPED until a PR runs it.
