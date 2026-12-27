PASS

# TESTS: shortlinks-api, wire hardening (QA: Sentinel, 2026-12-27)

I checked the work against SPEC.md (raw-socket conformance tests and Host guard) without
changing any app code. I added one file, `tests/test_acceptance_wire.py` (59 tests), with its own
raw-socket client, its own uvicorn fixture (`port=0`, both parsers) and its own inputs. It covers
AC 1-18. I did not reuse helpers from `test_wire.py`/`test_hostguard.py`. The previous round's
report (v1 spec, 185 tests) is in git at `b73b8d9:projects/internal/shortlinks-api/TESTS.md`.

## Build and test run (project `.venv`)

- `python -m pip install -e ".[dev]"`: exit 0. `import httptools` works (httptools 0.9.0,
  uvicorn 0.56.0).
- `python -m ruff check . && python -m compileall -q src`: `All checks passed!`, exit 0.
- `python -m pytest -q`: **326 passed, 5 skipped**, exit 0, 28 s. 185 tests are from v1, 87 are
  the builder's and 54 are mine. The 5 skips are rows in my spot-check table that are pinned
  only for httptools and so skipped under h11. The full h11 table is pinned in `test_wire.py`.
  The one warning is Starlette's httpx deprecation and does no harm.
- `git diff --name-only -- tests/`: empty. No existing test file was modified.

## Acceptance criteria

| AC | Criterion | Result | Evidence |
|----|-----------|--------|----------|
| 1 | install exits 0, `import httptools` | PASS | gate run; `test_ac01_httptools_importable` |
| 2 | deps have `httptools>=`, `starlette>=1.0.1`, no `uvicorn[standard]` | PASS | `test_ac02_dependencies` (parses pyproject with tomllib) |
| 3 | ruff + compileall exit 0 | PASS | `test_ac03_ruff_and_compileall` |
| 4 | pytest > 185 passed, no existing test modified | PASS | 326 passed; `test_ac04_no_existing_test_modified` |
| 5 | `HTTP_PARSER == "httptools"` | PASS | `test_ac05_http_parser_constant` |
| 6 | README (both places) and `.factory/project.json` run with `--http httptools` | PASS | `test_ac06_run_commands` (also checks that no README run command lacks the flag; skips the json part when `.factory/` is absent, since it is gitignored) |
| 7 | test_wire passes in < 30 s; ids cover every row for both parsers | PASS | `test_ac07_collected_ids_cover_every_row_for_both_parsers`, `test_ac07_wire_suite_passes_under_30s` (subprocess, about 10 s) |
| 8 | httptools rows assert exact statuses + closed | PASS | `test_ac08_ac09_wire_tables_match_spec` (compares `test_wire.expected_table()` to SPEC F3 cell by cell); my own socket spot checks `no_host` ([400], True), `chunk_ext` ([422], False), `cl_te` ([400], True), `empty_host` ([200], False), plus `host:`/`HOST:` duplicate and a `\x7f` Host value, both ([400], True) |
| 9 | h11 column pinned; `cl_te` = ([422, 200], False) citing §6.3 | PASS | same table test; my spot check sees ([422, 200], False) for h11 `cl_te` on a live socket |
| 10 | no hardcoded server port | PASS | `test_ac10_no_hardcoded_server_port` (AST: the only `Config(port=...)` is `0`) |
| 11 | `is_valid_host` list in `tests/test_hostguard.py` | PASS | `test_ac11_hostguard_module_covers_list`, plus my own `test_ac11_valid`/`invalid`, with extra inputs `a:65536`, `a\r`, `\x00`, `[::1]]` and the Arabic-Indic digit port `a:\u0661` |
| 12 | TestClient bad Host is 400 + body + `connection: close`; good Host is 200 | PASS | `test_ac12_testclient` |
| 13 | hand-built ASGI scope: 1.1 without Host is 400, handler not reached; 1.0 is 200; lifespan passes through | PASS | `test_ac13_asgi_scope`, `test_ac13_lifespan_passthrough` |
| 14 | not `BaseHTTPMiddleware` | PASS | `test_ac14_not_base_http_middleware` |
| 15 | raw POST under httptools is [201], `short_url` starts `http://a/` | PASS | `test_ac15_post_201_reflects_host` |
| 16 | README "Wire hardening" section, warning and command | PASS | `test_ac16_readme_wire_section` |
| 17 | TESTS.md break-it section, mutations a-e each with red test ids | PASS | `test_ac17_break_it_section`; the builder's table is below. I re-ran a and e myself (see QA mutations: m6 is a). |
| 18 | docstring credits `davidfowl/wirelab`, `method only` | PASS | `test_ac18_docstring_credit` |

## QA mutation pass (Sentinel, on a temp copy)

Each mutation was applied to a copy run with `PYTHONPATH=<copy>/src` and checked with
`test_hostguard.py`, `test_wire.py` and `test_acceptance_wire.py`. I first planted a probe (400 changed to 401) to
confirm the copy was the code under test: 24 failed.

| # | Mutation | Result |
|---|----------|--------|
| m1 | drop the `connection: close` header from the 400 | 18 failed |
| m2 | port limit `<= 65536` | 1 failed, my `test_ac11_invalid[b'a:65536']`. The builder's tests miss this boundary (they only try 99999 and 123456). |
| m3 | skip the `IPv6Address` parse of `[...]` | 4 failed |
| m4 | accept an empty port (`a:`) | 2 failed |
| m5 | `if hosts and is_valid_host(hosts[0])` (ignores duplicates) | 4 failed |
| m6 | remove `add_middleware(HostGuardMiddleware)` (= builder mutation a) | 22 failed |

## Notes (non-blocking)

- `is_valid_host` accepts an IPv6 zone ID (`[fe80::1%eth0]`), because Python's `IPv6Address`
  parses scope IDs. RFC 3986 `IP-literal` has no zone ID (RFC 6874 adds one, percent-encoded as `%25`).
  This is harmless for a syntax guard. If it matters, record it as a follow-up for the trusted-host idea.
- The reflected `short_url` (AC 15) is by design. The README warning covers it, and an allow-list
  is out of scope.

## Break-it check (wire)

2026-12-27, wire-hardening spec, task 7. Each mutation was applied by hand, the full suite was
run (`python -m pytest -q`), and the mutation was reverted. Every mutation turned at least one
test red. Baseline: 272 passed.

| # | Mutation | Result | Red test ids |
|---|----------|--------|--------------|
| a | Delete `app.add_middleware(HostGuardMiddleware)` in `create_app()` | 17 failed | `test_hostguard.py::test_testclient_bad_host_rejected`, `::test_testclient_bad_host_does_not_create`, `::test_asgi_http11_without_host_is_400_and_handler_not_reached`; `test_wire.py::test_wire[httptools-no_host]`, `[httptools-two_host]`, `[httptools-abs_no_host]`, `[httptools-host_path]`, `[httptools-host_at]`, `[httptools-host_space]`, `[httptools-host_badv6]`, `[httptools-host_bigport]`, `[h11-host_path]`, `[h11-host_at]`, `[h11-host_space]`, `[h11-host_badv6]`, `[h11-host_bigport]`; `test_acceptance.py::test_ac01_lint_and_compile` (unused import) |
| b | `HTTP_PARSER = "h11"` | 29 failed (after fix, see note) | `test_wire.py::test_wire[httptools-*]` (all 21 rows), `test_wire[h11-bare_lf]`, `[h11-obs_fold]`, `[h11-cl_te]`, `[h11-chunk_ext_ctl]`, `[h11-chunk_ext_empty]`, `[h11-chunk_size_sp]`, `test_tables_cover_every_vector`, `test_run_command_uses_shipped_parser` |
| c | Duplicate-Host check allows 2 (`1 <= len(hosts) <= 2`) | 2 failed | `test_hostguard.py::test_middleware_alone[1.1-headers2-False]`, `test_wire.py::test_wire[httptools-two_host]` |
| d | `is_valid_host` accepts `/` (added to the reg-name characters) | 2 failed | `test_hostguard.py::test_invalid_hosts[b'a/b']`, `test_hostguard.py::test_middleware_alone[1.1-headers3-False]` |
| e | Remove the `http_version == "1.1"` condition | 5 failed | `test_hostguard.py::test_asgi_http10_without_host_passes`, `::test_middleware_alone[1.0-headers4-True]`, `::test_middleware_alone[2-headers5-True]`, `test_wire.py::test_wire[httptools-http10_no_host]`, `[h11-http10_no_host]` |

Notes:

- **Mutation b was green at first (272 passed).** The first version of `test_wire.py` chose each
  table by parser name and never read `HTTP_PARSER`. The fix: the strict `SHIPPED_TABLE` now
  applies to whichever parser `HTTP_PARSER` names, other parsers use `DOCUMENTED_TABLES`, and
  `test_run_command_uses_shipped_parser` checks that `.factory/project.json` and README run
  `--http <HTTP_PARSER>`. Mutation b was re-run after the fix and gave 29 failed.
- In mutation a, `h11-no_host`, `h11-two_host` and `h11-abs_no_host` stay 400 without the guard,
  because h11 rejects a missing or duplicated Host itself. httptools does not; that gap is what
  the guard closes.
- Mutation d is caught only by unit tests, not by `test_wire[*-host_path]`: `evil.example/abc?x=`
  also contains `?`, which is still rejected.
