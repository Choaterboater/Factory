PASS

# TESTS: mcp-pack-check (Sentinel, 2026-12-26)

Checked against SPEC.md, using the project's own `.venv/Scripts/python.exe` on Windows 11 with network access.
Builder's tests: 52. I added `tests/test_acceptance.py` (11 tests), for **63 passed in 82 s** in total.
I didn't change any app code.

## Gates (rerun by me)

| Gate | Result |
|---|---|
| `python -m pip install -e ".[dev]"` | exit 0 |
| `python -m ruff check .` | All checks passed |
| `python -m compileall -q src` | exit 0 |
| `python -m pytest -q` | `63 passed in 82.28s` |

## Criteria

| # | Result | Evidence |
|---|---|---|
| 1 | PASS | All three gates above exit 0. |
| 2 | PASS | 63 passed, 0 failed, 0 errors, 82 s (limit 10 min). |
| 3 | PASS | `test_acceptance::test_c3_template_removed_and_pyproject`: server.py and test_server.py are gone, `jsonschema>=4.18` is declared, `mcp` is not, both scripts point to `cli:main`, and the `slow` marker is registered. |
| 4 | PASS | `test_cli::test_help_module` and `test_help_console_scripts[both]`. I also ran both `.exe --help` by hand. |
| 5 | PASS | `test_slow::test_notes_mcp_passes`, plus a live `mcp-pack-check ../notes-mcp` run: 13 PASS rows in the spec order, exit 0, `RESULT: PASS (13 passed, 0 failed, 0 warned, 0 skipped)`. |
| 6 | PASS | `test_slow::test_broken_entry_fails`, plus my `test_c6_broken_entry_row_set_is_exact`: exactly 7 rows, so no stderr-tail line matches the row regex. The `cannot import name 'mian'` line is indented 6 spaces. Output ends `RESULT: FAIL (4 passed, 2 failed, 0 warned, 1 skipped)`. About 11 s, no hang. |
| 7 | PASS | `test_slow::test_bad_schema_fails_and_cleans_temp`, plus a live `--json` run: `schema:bad_tool` is the only FAIL, and the exit code is 1. |
| 8 | PASS (by hand) | After the suite, `git status --porcelain -- ../notes-mcp tests/fixtures` shows only `?? tests/fixtures/`, because the whole project folder is still untracked before the ship step. `find` shows no `build/`, `dist/` or `*.egg-info` in either tree. The fixtures hold only their 3 source files each. |
| 9 | PASS | `test_slow::test_bad_schema_fails_and_cleans_temp` (no `mcp-pack-check-*` left in TEMP) and `test_keep_venv_keeps_and_reports`. After all runs, `%TEMP%` has 0 `mcp-pack-check-*` entries. |
| 10 | PASS | `test_probe::test_ok_all_pass` |
| 11 | PASS | `test_probe::test_crash_at_start` |
| 12 | PASS | `test_probe::test_never_answer_times_out` (about 3.5 s) |
| 13 | PASS | `test_probe::test_hang_on_eof_is_killed`. Also checked live: an installed server that hangs on EOF, launched through the real console-script `.exe`, was killed with `--exit-timeout 2`. The run took 13 s and left no stray processes. |
| 14 | PASS | `test_probe::test_exit_nonzero` |
| 15 | PASS | `test_probe::test_noisy_stdout` |
| 16 | PASS | `test_probe::test_paged` |
| 17 | PASS | `test_probe::test_env_probe_minimal_env`, plus my `test_c17_cli_*` (2 tests), which go through `cli.main` → `run_checks` → `probe`. The parent's `PACKCHECK_SECRET_PROBE=leak` doesn't reach the server, and `--env ...=given` does. |
| 18 | PASS | `test_probe::test_ok_all_pass` records `initialize, notifications/initialized, tools/list`. |
| 19 | PASS | `test_checks::test_check_schema_pass/fail`, including `propertys` (PASS). |
| 20 | PASS | `test_checks::test_check_description_pass/fail` |
| 21 | PASS | `test_checks::test_read_scripts_*`, `test_pick_script_several` |
| 22 | PASS | `test_cli::test_missing_dir_exits_2` etc., plus my `test_c22_usage_errors_subprocess` (no pyproject, `--env NOEQUALS`, bad TOML). Each run through the real subprocess gives exit 2, empty stdout and a one-line stderr. |
| 23 | PASS | `test_cli::test_no_scripts_fails_without_venv` (`make_venv` raises if it gets called) |
| 24 | PASS | `test_cli::test_install_failure_cleans_up` |
| 25 | PASS | `test_cli::test_json_output` |
| 26 | PASS | `test_acceptance::test_c26_readme`: the 9 rows, all flags, exit codes, the runs-target-code warning, the minimal env, the folder mismatch, the MIT credit, and the exact CI step. |

## Extra checks (spec rules not numbered as criteria)

- `test_tools_list_error_still_runs_exit_and_stdout_rows`: when `tools/list` returns an error, `clean-exit` and `stdout-clean` still run (dependency rule).
- `test_script_found_never_uses_path`: the script name is `python`, which is on PATH but not in the venv, and the result is `FAIL script-found` (AGENTS rule 4).
- `test_clean_exit_traceback_in_stderr_fails`: exit 0 with a Traceback on stderr gives `clean-exit` FAIL.

## Mutation pass (temp copy, `PYTHONPATH=<copy>/src`, fast suite)

| Planted bug | Caught? |
|---|---|
| M1 `minimal_env` copies the whole parent env | yes (3 failed) |
| M2 remove `server.kill()` (both calls) | caught only as a **hang**: see note |
| M3 don't send `notifications/initialized` | yes |
| M4 CLI passes `env=None` to probe | yes, only by my new `test_c17_cli_*` (the builder's test called `minimal_env` directly) |
| M5 PATH fallback in `script-found` | survived at first; caught after I added `test_script_found_never_uses_path` |
| M6 drop the root `type == "object"` rule | yes |
| M7 skip temp cleanup | yes |
| M8 drop the Traceback-in-stderr check | survived at first; caught after I added `test_clean_exit_traceback_in_stderr_fails` |

**Note on M2 (not a failure of the shipped code):** with the kill removed, `probe()` never returns.
`finish_readers()` calls `pipe.close()` while a reader thread is still blocked in `readline()`, and on Windows
`BufferedReader.close()` waits for that thread's lock. The shipped code always kills before it closes, and the
live launcher test shows that killing the console-script `.exe` also takes down its python child. The hazard
is still there: any future case where a grandchild survives the kill (a server that spawns its own subprocess
and holds the pipes) would hang the checker rather than time out. That breaks AGENTS rule 3 ("every wait has a
timeout"). Suggested hardening for a later round: skip `pipe.close()` when the reader thread is still alive
after the join (the reader threads are daemons). I'm noting it here rather than failing the build, since no
criterion covers it and no current target triggers it.
