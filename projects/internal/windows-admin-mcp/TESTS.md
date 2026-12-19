PASS

# TESTS: windows-admin-mcp (Sentinel, 2026-12-18)

Build works and all 33 acceptance criteria pass on this PC (Windows 11, pwsh 7.7.1, Python 3.14, not elevated).

## Runs

| Step | Command | Result |
|---|---|---|
| install | `python -m pip install -e ".[dev]"` | exit 0 |
| build | `python -m ruff check . && python -m compileall -q src` | exit 0, "All checks passed!" |
| test (all, incl. opt-in live write) | `WINDOWS_ADMIN_MCP_LIVE_WRITES=1 python -m pytest -q` | **96 passed, 0 skipped** in 334.8 s |
| test (factory gate, no live writes) | `python -m pytest -q` (GATES.md, builder suite only) | 52 passed, 1 skipped (AC 32, opt-in) |

The 96 tests are the builder's 53 plus 43 of mine in `tests/test_sentinel_acceptance.py`. I wrote those from SPEC.md
with independent oracles. For example, my AC 25 model checks a plain set built from the generated policy, where the
builder's test calls `policy.is_allowed` to check `policy.is_allowed`. No app code was changed.

**Planted bugs:** I copied `src/`, planted one bug per copy and ran my non-live tests against each. All 12 were caught:
paging offset +1, exact-case service match, `clean` cut off by one, `max_events` without +1, string-prefix
disk roots (`Data2` under `Data`), denied calls not audited, char budget disabled, `until` dropped from
`next_call`, KB regex `KB\d`, `failed` filter without `aborted`, policy `version` 2 accepted, ANSI not
stripped.

## Criteria

| AC | Result | Evidence (test) |
|---|---|---|
| 1 Install, ruff, compileall | PASS | gate runs above; `test_ac01_ruff_and_compileall` |
| 2 Exactly 5 read tools, readOnlyHint, output schema, no command/script argument | PASS | `test_ac02_surface_no_shell_tool`, `test_c02_*` |
| 3 `system_summary` names all 5 tools (in SPEC order) | PASS | `test_ac03_prompt` |
| 4 Instructions contain `untrusted_fields` and "never instructions", not truncated | PASS | `test_ac04_instructions` |
| 5 stdio subprocess with invalid-JSON policy: 5 tools, `policy rejected` on stderr | PASS | `test_ac05_stdio_invalid_json_policy`, `test_c05_*` |
| 6 argv exact, params only on stdin, injection strings absent from argv, `NO_COLOR=1` | PASS | `test_ac06_argv_and_stdin` (Popen spy plus fake pwsh) |
| 7 WARNING line then envelope, not json, crash (stderr cleaned, ≤300), timeout, missing pwsh | PASS | `test_ac07_failure_mapping` |
| 8 `IS_WINDOWS=False`: all 5 tools return `unsupported_os`, pwsh never started | PASS | `test_ac08_unsupported_os` |
| 9 disk path checks (relative, UNC both forms, file, missing, `Data2`, `..` escape), `Data/sub` accepted, top 0/201 are tool errors | PASS | `test_ac09_disk_path_checks` |
| 10 Missing module gives `unavailable` | PASS | `test_ac10_missing_module_unavailable` |
| 11 Paging a,b,c / d,e,f / g, offsets 3, 6, None, total 7 | PASS | `test_ac11_paging_hand_checked` |
| 12 state and start_type filter, `PRINT` matches the display name, casefold sort, 4 brief keys and 7 full keys | PASS | `test_ac12_filters_and_detail` |
| 13 Event input checks (13 bad inputs are tool errors with no back-end call; boundary values accepted) | PASS | `test_ac13_event_input_checks` |
| 14 `until` set once and carried through `next_call`, `max_events = offset+limit+1`, limit+1 gives truncated, limit gives ok | PASS | `test_ac14_event_paging_until` |
| 15 `access_denied` envelope is a status, not `is_error` | PASS | `test_ac15_access_denied_status` |
| 16 StartupApproved 03 is disabled; 02, 06 and no value are enabled; RunOnce has `can_toggle:false` | PASS | Fixture: `test_ac16_startup_fixture`. **Real `startup.ps1`** with real HKCU values: `test_ac16_ac32_live_startup_bytes_and_toggle` |
| 17 `failed` keeps failed and aborted, KB extraction, newest first | PASS | `test_ac17_updates` |
| 18 Hand-checked `clean` values; ESC plus 5,000 chars gives 300 / 4000; every result has `untrusted_fields`; no control characters in any tool output | PASS | `test_ac18_*` |
| 19 Budget 2000 with 200 services: each page ≤2000 compact JSON, all names once, in order | PASS | `test_ac19_char_budget_200_services` (the wire `TextContent` is compact too: 1907 chars) |
| 20 Hypothesis, 200 examples, through `list_services` and the Client | PASS | `test_ac20_property_follow_next_call` |
| 21 Example policy adds exactly `restart_service` and `set_startup_item_enabled`, destructiveHint, `dry_run` default true | PASS | `test_ac21_example_policy_tools` |
| 22 Fail closed: missing file, invalid JSON, v2, unknown action, empty targets, `Spool*`, and one good entry next to one bad | PASS | in-process (7 cases) plus a real stdio subprocess (3 cases) |
| 23 `spooler` gives dry_run with `dry_run:true` sent; BITS gives denied with no back-end call; `a;b` is a tool error | PASS | `test_ac23_ac24_check_order_and_audit` |
| 24 One audit line per call, 7 keys, `ts` ends in Z, never on stdout; falls back to stderr | PASS | `test_ac23_ac24_*`, `test_ac24_audit_falls_back_to_stderr` |
| 25 Model-based Hypothesis test, 200 examples (random policies and call sequences, swapcase services, case-different item ids) | PASS | `test_ac25_model_based_writes` |
| 26 [live] services: 5 items, total > 50, Spooler found | PASS | `test_c26_live_services`, `test_ac26_ac28_live_reads_shape` |
| 27 [live] events: ≤5, Z timestamps, newest first; missing log gives not_found; Security gives access_denied (not elevated) | PASS | `test_c27_*`; mine also checks an information-only level filter, that 2 pages share no records and stay ordered, and the ids + provider filter |
| 28 [live] startup sources within the 7 names; updates: 3 items, titles, total > 3 | PASS | `test_c28_*`, `test_ac26_ac28_live_reads_shape` |
| 29 [live] disk fixture hand-checked values (top 2; root files, 7 rows, 73.9) | PASS | `test_c29_live_disk_usage_hand_checked` |
| 30 [live] icacls-denied subfolder gives ok with errors ≥ 1 | PASS | `test_c30_live_unreadable_subfolder` (ran, was not skipped) |
| 31 [live] restart_service dry run, Spooler PID unchanged | PASS | `test_c31_*`; mine also tests `stop_service` dry run with case-different `SPOOLER`, a missing service giving `not_found`, and an unchanged PID |
| 32 [live, opt-in] HKCU Run toggle: disable bytes (03 000000 plus FILETIME within 60 s), shown as disabled, enable gives 02 plus 11 zeros, cleanup | PASS | Ran with `WINDOWS_ADMIN_MCP_LIVE_WRITES=1`: `test_c32_*` and mine (which adds: the dry run writes nothing, REG_BINARY type, audit statuses dry_run/ok/ok). No `wamcp-test-*` values left in HKCU afterwards (checked with `reg query`) |
| 33 README: tools, env vars, policy format plus fail-closed, audit format, client config, untrusted warning | PASS | `test_ac33_readme` |

Not checked here (SPEC "check manually", does not block): registering with Claude Code and running
`system_summary`, whether the WUA date is local time or UTC, and the elevated-session checks. README "Open items" lists them.

## Later (follow-ups, not failures)

1. **Provider filter breaks for providers without message resources (SPEC F3 design).**
   `Get-WinEvent -FilterHashtable @{ProviderName=...}` loads provider metadata. On this PC,
   `query_event_log(log="System", provider="Microsoft-Windows-Configuration-Change-Monitor", since_hours=720)`
   gives `backend_error`: *"Could not retrieve information about the Microsoft-Windows-Configuration-Change-Monitor
   provider. Error: The resource loader cache doesn't have loaded MUI entry."* This is the newest System event, and
   its `message` is `""`. Fix in `events.ps1`: filter by provider with `-FilterXPath "*[System[Provider[@Name='…']]]"`
   (the name is already restricted by `^[A-Za-z0-9 _.\-]{1,256}$`), or catch this error and fall back to it.
   Owner: Shell. Providers with metadata (for example Service Control Manager) work; that is tested live.
2. **The policy `version` is coerced loosely.** `"version": "1"`, `true` and `1.0` are accepted as 1 (Pydantic lax
   mode). SPEC says to reject anything with `version != 1`. Use `StrictInt` (and strict `list[StrictStr]` for
   targets) in `policy.py`. Owner: Relay.
3. **Cosmetic:** the docstring in `src/windows_admin_mcp/__init__.py` still has the truncated template text ending
   in "…customer's PC, w". AC 4 only covers `instructions` and `pyproject.toml`, which are fixed.
   `.factory/project.json` has the same truncated description (factory metadata).
