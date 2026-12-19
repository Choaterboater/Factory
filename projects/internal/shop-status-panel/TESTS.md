PASS

# TESTS: shop-status-panel (Sentinel, 2026-12-19)

Checked against SPEC.md, not the README or code comments. My acceptance tests are in
`tests/test_acceptance.py` (81 tests, separate mock upstream and fake clock, no network). The builder's 61 tests also
run. The app code was not changed.

## Build and test run (this machine, Windows 11, Python venv)

| Command | Result |
|---|---|
| `python -m pip install -e ".[dev]"` | exit 0 |
| `python -m ruff check .` | `All checks passed!` |
| `python -m compileall -q src` | exit 0, no output |
| `python -m pytest -q` | `142 passed, 1 warning in 2.55s` (the warning is Starlette's httpx deprecation notice, not ours) |
| `pip wheel .` | wheel contains `shop_status_panel/static/panel.html` |
| `node --check` on the page's inline script | OK |

## Acceptance criteria

| AC | Result | Evidence (tests in `tests/test_acceptance.py`) |
|---|---|---|
| 1 install; `httpx`, `tzdata` runtime deps | PASS | install exit 0; `test_ac1_runtime_deps` |
| 2 ruff, compileall, pytest clean | PASS | see table above |
| 3 items routes/models/store gone | PASS | `test_ac3_items_gone` (`/items`, `/items/1` → 404; no `ItemStore`/`Item*` classes in src) |
| 4 `/health` 200 + version, no token needed | PASS | `test_ac4_health_without_token` (version also matches pyproject) |
| 5 nothing configured → five `not_configured` tiles, fixed fields | PASS | `test_ac5_nothing_configured` (order, labels, exact field set) |
| 6 shortlinks 500 / ConnectError doesn't fail response | PASS | `test_ac6_one_source_failing[http500,connect]` |
| 7 paging 0/100/200, stop on short page; exactly 100 → one extra request | PASS | `test_ac7_paging_250`, `test_ac7_exactly_100`, `test_ac7_empty_upstream` |
| 8 dedupe by `code` across pages | PASS | `test_ac8_dedupe` |
| 9 top 3, clicks desc then code asc, zeros excluded, value null | PASS | `test_ac9_*` (3 tests incl. tie ordering and all-zero) |
| 10 runaway upstream stops at 1000 pages, `page limit` in detail | PASS | `test_ac10_runaway` (exactly 1000 requests) |
| 11 early baseline → 0 then 42, detail null | PASS | `test_ac11_early_baseline` |
| 12 late baseline → `since 09:12`, stays | PASS | `test_ac12_late_baseline`, `test_ac12_sixteen_minutes_is_late` |
| 13 new Berlin day at 23:00 UTC; 23:30 UTC 19th = 20th | PASS | `test_ac13_next_local_day`, `test_ac13_utc_2330_is_next_day_in_berlin` (DB day key checked) |
| 14 total drops → reset, `since HH:MM` of reset, counts up | PASS | `test_ac14_reset_on_drop` |
| 15 baseline survives restart | PASS | `test_ac15_restart` (two fresh apps on the same DB) |
| 16 shortlinks failure → stale/error, baseline unchanged | PASS | `test_ac16_failure_keeps_baseline` (DB rows compared), `test_ac16_failure_on_new_day_creates_no_baseline` |
| 17 tasks `7` / invoices `1250.5 EUR` ok | PASS | `test_ac17_tasks_and_invoices` |
| 18 bad bodies → `error`, value null, detail | PASS | `test_ac18_bad_values_are_errors` × 28 (404, not JSON, missing, string, true, false, NaN, ±Infinity, null, list, bare number, read/connect timeout, for both tiles); `test_ac18_response_json_never_contains_nan` |
| 19 stale keeps value + `updated_at`, recovers to ok | PASS | `test_ac19_stale_then_ok`, `test_ac19_stale_is_per_process_not_shared` |
| 20 `/` serves `static/panel.html` as text/html | PASS | `test_ac20_served` (with and without token), `test_ac20_page_in_wheel_layout`, wheel check above |
| 21 no `type="module"`, ES5-safe script | PASS | `test_ac21_es5` (substring checks on `<script>` bodies); `node --check` OK |
| 22 self-contained page | PASS | `test_ac22_self_contained` (also no `@import`/`url(`) |
| 23 required hooks and element ids | PASS | `test_ac23_hooks`, `test_ac23_page_behaviour_details` (backoff 5/10/20/40/60, `X-Panel-Token`, 6 h reload, `textContent` only) |
| 24 portrait/landscape media rules | PASS | `test_ac24_orientation` |
| 25 token: 401/200 matrix, `/` and `/health` open, `compare_digest` | PASS | `test_ac25_token`, `test_ac25_non_ascii_token_does_not_crash`, `test_ac25_uses_compare_digest` (spy) |
| 26 cache: 10 s reuse, 16 s refetch, `0` disables, default 15 | PASS | `test_ac26_cache` (3 upstream requests per round, same `generated_at`), `test_ac26_cache_zero_disables`, `test_ac26_cache_default_is_15`, `test_ac26_cache_not_bypassed_by_token_query` |
| 27 invalid `PANEL_TZ` → `ValueError` naming it | PASS | `test_ac27_invalid_tz[Mars/Olympus, "", ../etc/passwd]`, `test_ac27_valid_tz_reported` |
| 28 README content | PASS | `test_ac28_readme` (env table, LAN run, home screen, `?token=`, Stay awake / Fully Kiosk, Wake Lock needs HTTPS, no tasks/invoices API + JSON shape) |

Extra probes (all pass): 10^15 clicks summed exactly; malformed link rows (missing/str/negative/bool clicks, non-string
code) give `error`, not a number; a 302 from a JSON source is an error and is not followed.

## Live run

uvicorn with `PANEL_TZ=Europe/Berlin`, `PANEL_TOKEN=tok`, against a real fake upstream on another port (links
300/12/0, tasks `7`, invoices `{"value": "12"}`): `/health` 200; `/api/summary` without token 401; with header 200,
`clicks_total` 312, `top_links` `docs-home` 300 then `promo` 12 (zero excluded), `clicks_today` 0 `since 07:11`
(late first baseline), `open_tasks` 7, `invoices_today` `error` `"value" is not a number`; `/` 200 `text/html`.

## Planted-bug run (my 81 tests, each bug on a copy of `src/` via `PYTHONPATH`)

| Bug | Failing tests |
|---|---|
| dedupe removed | 4 |
| `true` accepted as a number | 5 |
| late-baseline flag removed | 4 |
| "today" taken in UTC instead of `PANEL_TZ` | 3 |
| cache window `<= 16 s` | 2 |
| last-good not stored (no stale state) | 3 |
| no baseline reset on drop | 2 |
| `?token=` ignored (header only) | 3 |

All 8 caught.

## Manual browser checks (B1-B4, non-blocking)

| Check | Result |
|---|---|
| B1 numbers show / in-place update | SKIPPED by Sentinel (no browser run). Forge reported tiles rendering in headless Chrome; in-place update not checked live. |
| B2 STALE / OFFLINE in browser | SKIPPED: needs a browser session. Server side covered by AC 16/19. |
| B3 rotate portrait/landscape | Forge reported screenshots in both orientations look fine; not re-checked. |
| B4 Android 5-7 phone | SKIPPED: no device attached. Script passes the ES5 checks and `node --check`. |

CI (`.github/workflows/internal-shop-status-panel.yml`, Ubuntu, Python 3.12): SKIPPED here, it runs on the pull request.
It uses the same install/lint/test commands as above.

## Notes for review (not failures)

- `Panel.summary` holds its lock while fetching. With a slow real shortlinks-api, each page can take up to the 5 s
  timeout, so the worst case is 1000 pages × 5 s and every panel waits that long. The mock-based AC 10 can't show
  this. The page's XHR gives up after 20 s and backs off, so it shows OFFLINE rather than hanging. A total deadline for
  the whole paging run would be a good follow-up.
- If the server clock moves backwards, the cache keeps serving the old summary until real time passes the old stamp.
  This doesn't matter in practice.
