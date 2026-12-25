PASS

# Tests: factory-nudge (Sentinel, 2026-12-25, after Patch round 1)

I ran the gates again myself instead of trusting GATES.md. All commands ran from `projects/internal/factory-nudge/` with `.venv` (Python 3.14):

- `python -m pip install -e ".[dev]"`: exit 0
- `python -m ruff check .`: `All checks passed!`, exit 0. This was the only failure last round, and FIXES.md round 1 fixed it.
- `python -m pytest -q -rs`: `99 passed`, 0 skipped, exit 0

The acceptance tests are in `tests/test_acceptance.py`, one or more per criterion. The CLI criteria run the real `python -m factory_nudge` in a subprocess with a clean env and an empty cwd.

**Mutation check.** I ran these on a temp copy, so the worktree was not touched:
- Making `poll.py`'s min_gap rule always true fails `test_c11_gap_table`.
- Changing `rules.py:79` `<= threshold` to `< threshold` fails `test_c4_threshold_edges`.

The tests catch real regressions.

| # | Criterion | Result | Test(s) |
|---|---|---|---|
| 1 | ruff 0, pytest 0 with no skips, fixture sha256 values unchanged | PASS | gate runs above, `test_c1_fixture_sha256` (both digests match SPEC) |
| 2 | paho is never imported (import, dry-run, ntfy) | PASS | `test_c2_no_paho_import`, plus the SPEC one-liner run by hand (exit 0) |
| 3 | Exact dry-run output at 14:12:42, no state file | PASS | `test_c3_dry_run_exact` |
| 4 | Threshold edges (00:53:37/38, 03:57:55/56) | PASS | `test_c4_threshold_edges` |
| 5 | Heartbeat edges, missing key, future heartbeat | PASS | `test_c5_heartbeat_edges`, `test_c5_future_heartbeat_not_stale` |
| 6 | Latest build per key (retries, pass row id 27 → 17, running row hides) | PASS | `test_c6_*` |
| 7 | Status split and hints, `(no error text)` | PASS | `test_c7_status_split_and_hints` |
| 8 | Stable fingerprints, `0933c83dbdab` | PASS | `test_c8_fingerprints` |
| 9 | Read-only proof (sha, counts, INSERT raises, os.remove) | PASS | `test_c9_read_only` |
| 10 | No repeat, 24 h reminder, `remind_after_h = 0` | PASS | `test_c10_no_repeat`, `test_c10_via_cli_toml_remind_off` |
| 11 | Count change and gap table | PASS | `test_c11_gap_table` |
| 12 | Error change, then Resolved (priority 2, tag `white_check_mark`), github-auth resolved | PASS | `test_c12_error_change_and_resolve` |
| 13 | Publish failure: state untouched, `--once` exits 1, retry next poll | PASS | `test_c13_*` |
| 14 | Corrupt state gives one stderr line and a valid file afterwards | PASS | `test_c14_corrupt_state`, `test_c14_other_bad_states_never_crash` |
| 15 | Atomic write (temp file in same folder, then `os.replace`) | PASS | `test_c15_atomic_write` |
| 16 | Model-based Hypothesis test, invariants (a)–(d), 400 examples | PASS | `test_c16_model`, plus the builder's `test_model_state.py` |
| 17 | ntfy wire format on 127.0.0.1, token, 500 raises | PASS | `test_c17_ntfy_wire`, `test_c17_ntfy_via_cli_server_from_toml` |
| 18 | MQTT topic, payload, QoS 1, password from env | PASS | `test_c18_mqtt_wire` |
| 19 | Config errors exit 2 with one stderr line (4 cases) | PASS | `test_c19_*` |
| 20 | Precedence `--db` > `FACTORY_DB` > TOML, `--threshold 60` | PASS | `test_c20_precedence`, `test_c20_default_nudge_toml_in_cwd` |
| 21 | `run_loop` and Ctrl-C | PASS | `test_c21_run_loop`, `test_c21_main_interval_and_ctrl_c` |
| 22 | Workflow file, no `factory/` diff, README env vars and `schtasks` | PASS | `test_c22_*`, `git diff main --stat -- ../../../factory` (empty) |

## Extra checks
- I ran `python -m factory_nudge --once --dry-run` against the **live** `D:/factory/factory.db`: exit 0, and the output is exactly the two AC3 blocks (18 unshipped `0933c83dbdab`, plus GitHub signed out).
- `.gitignore` covers `.venv`, `.hypothesis`, `.pytest_cache`, `.ruff_cache` and `__pycache__`. I checked each one per file with `git check-ignore -v`.

## SKIPPED (does not block)
- **CI run on GitHub Actions (Python 3.12):** this needs a pushed branch or PR. Locally I only have 3.14. The workflow file is correct as text (3.12, both `paths:`, working-directory, and the three commands).
- **Real ntfy/MQTT delivery to a phone:** this is SPEC's "check by hand after merge".

## Note for the next step
- The project folder and `.github/workflows/internal-factory-nudge.yml` are still **untracked** on `factory/internal-factory-nudge`. The shipper must stage both paths, the workflow especially, because it sits outside the project folder.
