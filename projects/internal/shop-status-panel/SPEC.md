# SPEC: shop-status-panel

*Atlas, 2026-12-19. Plan only, no code. Based on RESEARCH.md (Scout, 2026-12-19); REVERSE.md is empty.*

## What it is, and for whom

A small FastAPI server that turns a spare Android phone or tablet into an always-on desk display of our business
numbers. The server gathers the numbers (shortlink clicks today, total clicks and top links from our own
`shortlinks-api`; open tasks and today's invoices from optional JSON URLs) and serves one plain HTML page that the phone
opens full-screen. The phone installs nothing: open one URL, add it to the home screen. It is for the user (internal
customer) and anyone on the shop LAN who wants the numbers visible without opening a laptop. It must show the right
number or say loudly that it can't, never a stale or made-up number that looks fresh.

## Decisions that shape the plan

| Decision | Why (RESEARCH.md finding) |
|---|---|
| Stay on the `api-fastapi` scaffold, no React/Vite, no Node build step. | F2: the folder and CI are Python. Pain point "old devices get a blank page": a hand-written ES5 page beats a bundled app on Android 5-7 WebViews. |
| The server calls `shortlinks-api`; the page only calls our server. | F3: shortlinks-api has no CORS and no totals. Server-to-server avoids both. |
| "Clicks today" = current total minus a baseline stored in SQLite, in one server time zone. | F3 (only cumulative `clicks` exist) and phonebox #2029 (phone clock not trusted). |
| Tasks and invoices are generic JSON sources, off by default, shown as "not connected". | F1: no tasks or invoices API exists. Never show a placeholder number. |
| Plain polling plus visible data age and a STALE state. | Pain point "dashboard silently shows stale numbers" (HA, Node-RED threads). |
| Update changed text in place; dark, large digits; CSS-only portrait/landscape. | phonebox #1976 (flash every 30 s), #2010 (night readability), #1966 (rotation). |

Extra fact found while planning: `shortlinks-api` lists links `ORDER BY created_at DESC`, so a link created while the
server is paging shifts every later page by one. The pager must **de-duplicate by `code`** or it double-counts a link.

## Language, framework, how it runs

- Python >= 3.11, FastAPI, `httpx` (sync client, now a runtime dependency), `sqlite3` from the standard library,
  `zoneinfo` with `tzdata` as a runtime dependency (Windows has no system tz database). No new dev dependencies:
  tests mock upstreams with `httpx.MockTransport`.
- The page is one static file `src/shop_status_panel/static/panel.html` (inline CSS, inline ES5 script), served by
  FastAPI. Make sure hatch includes it in the wheel (it lives inside the package, so the default include works; the test
  in AC 20 proves it is served).
- App factory: `create_app(settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None,
  clock: Callable[[], datetime] | None = None) -> FastAPI`. Module-level `app = create_app()` stays for uvicorn. Tests
  pass a `MockTransport`, a fake clock returning aware datetimes, and a `tmp_path` database.
- Settings from environment variables (read in `Settings.from_env()`, plain dataclass is fine):

| Variable | Default | Meaning |
|---|---|---|
| `SHORTLINKS_API_URL` | unset | Base URL of shortlinks-api, e.g. `http://127.0.0.1:8001`. Unset → shortlinks tiles are `not_configured`. |
| `TASKS_URL` | unset | URL returning `{"value": <number>}` for open tasks. |
| `INVOICES_URL` | unset | URL returning `{"value": <number>, "unit": "EUR"}` (unit optional) for today's invoices. |
| `PANEL_TZ` | `UTC` | IANA zone used for "today". Invalid name → `create_app` raises `ValueError` naming the variable. |
| `PANEL_DB_PATH` | `panel.db` | SQLite file for click baselines. |
| `PANEL_TOKEN` | unset | If set, `/api/summary` requires it. |
| `PANEL_CACHE_SECONDS` | `15` | How long one computed summary is reused. |

- Run: `python -m uvicorn shop_status_panel.main:app --host 0.0.0.0 --port 8000`, then open
  `http://<pc-ip>:8000/` on the phone.

## Features

1. **Summary API** `GET /api/summary`: one JSON document with every tile, built from independent sources. One source
   failing never fails the response.
2. **Shortlinks source**: pages through `GET {SHORTLINKS_API_URL}/links?limit=100&offset=N`, de-duplicates by `code`,
   and produces the `clicks_total` and `top_links` tiles.
3. **Clicks today**: a per-day baseline in SQLite in `PANEL_TZ`, with honest flags when the baseline was taken late or
   had to be reset.
4. **Tasks and invoices JSON sources**: optional, `not_configured` when unset, `error` on bad data, never a fake number.
5. **The panel page** at `/`: ES5, no external files, dark large-digit layout, polling with backoff, data age and a
   STALE/OFFLINE banner, keep-awake when the browser allows it.
6. **LAN safety**: optional token on `/api/summary`, and a short server-side cache so several panels don't hammer
   shortlinks-api.

## Response contract (fixed, so tests are plain comparisons)

```json
{
  "generated_at": "2026-12-19T14:02:05+01:00",
  "tz": "Europe/Berlin",
  "poll_seconds": 30,
  "stale_after_seconds": 120,
  "tiles": [
    {"key": "clicks_today", "label": "Clicks today", "value": 42, "unit": null, "status": "ok",
     "detail": null, "updated_at": "2026-12-19T14:02:05+01:00", "items": []},
    {"key": "clicks_total", "label": "Total clicks", "value": 1234, ...},
    {"key": "top_links", "label": "Top links", "value": null, ..., "items": [{"label": "docs-home", "value": 300}]},
    {"key": "open_tasks", "label": "Open tasks", ...},
    {"key": "invoices_today", "label": "Invoices today", ...}
  ]
}
```

- Tiles always appear in exactly that order with exactly those five keys.
- `status` is one of `ok`, `stale`, `error`, `not_configured`.
- `value` is a number (int or float) or `null`. It is `null` whenever `status` is `error` or `not_configured`.
- `stale` means the source failed this time but succeeded earlier in this process: `value`, `items` and `updated_at`
  are the last good ones, `detail` holds the current error text.
- All timestamps are ISO 8601 with the `PANEL_TZ` offset. `updated_at` is when that source last succeeded (`null` if
  never).
- `clicks_today.detail` is `"since HH:MM"` (local time of the baseline) when the baseline is late or was reset (see AC 12 and 14),
  otherwise `null`.

## Acceptance criteria

All are checked with `python -m ruff check .`, `python -m compileall -q src` and `python -m pytest -q` from this folder.
No test touches the network: upstreams are `httpx.MockTransport`.

**Build and scaffold**

1. `python -m pip install -e ".[dev]"` succeeds; `httpx` and `tzdata` are in `[project].dependencies`.
2. `python -m ruff check .` and `python -m compileall -q src` report nothing; `python -m pytest -q` passes.
3. The template's `/items` routes, `Item` models and `ItemStore` are gone; `GET /items` returns 404.
4. `GET /health` returns 200 `{"status": "ok", "version": "<package version>"}` and needs no token even when
   `PANEL_TOKEN` is set.

**Summary API (feature 1)**

5. With no source variables set, `GET /api/summary` returns 200, the five tiles in the order above, each with
   `status: "not_configured"`, `value: null`, and `tz`, `poll_seconds: 30`, `stale_after_seconds: 120`,
   `generated_at` present.
6. With shortlinks-api mocked to return HTTP 500 and the tasks URL returning `{"value": 7}`, the response is still 200:
   the three shortlinks tiles are `error` with a non-empty `detail`, and `open_tasks` is `ok` with `value: 7`.
   The same holds when the shortlinks mock raises `httpx.ConnectError`.

**Shortlinks source (feature 2)**

7. With 250 mocked links (pages of 100, 100, 50) the server requests offsets 0, 100, 200 with `limit=100`, stops after
   the short page, and `clicks_total.value` equals the sum of all 250 `clicks`. An exactly-100-link upstream makes
   one extra request (offset 100, empty page) and stops.
8. De-duplication: the mock returns the same link (same `code`) at the end of page 1 and the start of page 2 (as
   happens when a link is created mid-paging). It is counted once in `clicks_total`.
9. `top_links.items` holds at most 3 entries `{label: code, value: clicks}`, sorted by clicks descending then code
   ascending, excluding links with 0 clicks; `top_links.value` is `null` and `status` is `ok`. With no clicked links,
   `items` is `[]`.
10. A runaway upstream (always returns a full page of new codes) stops after 1000 pages with the shortlinks tiles in
    `error` and `detail` mentioning the page limit; the request does not hang.

**Clicks today (feature 3)** (fake clock, `PANEL_TZ=Europe/Berlin`, database in `tmp_path`)

11. First successful fetch at 00:05 local with total 100 → `clicks_today.value == 0`, `detail` null. Later the same
    day, total 142 → `value == 42`.
12. First successful fetch of a day at 09:12 local (more than 15 minutes after local midnight) → `value == 0` and
    `detail == "since 09:12"`; later that day the detail stays `"since 09:12"`.
13. The next local day (clock moved past midnight Berlin time, which is 23:00 UTC in winter) starts a new baseline:
    total 150 at 00:01 → `value == 0`; total 155 → `value == 5`. A fetch at 23:30 UTC on 2026-12-19 counts as
    2026-12-20 in Berlin.
14. Total drops below the baseline (a link was deleted): `value == 0`, the baseline is reset to the current total, and
    `detail` becomes `"since HH:MM"` of the reset; further clicks count up from there.
15. Baselines survive a restart: a second `create_app` on the same database file, same day, returns the same
    `clicks_today.value` for the same total.
16. When shortlinks-api fails, `clicks_today` follows the same `stale`/`error` rule as the other shortlinks tiles and
    the stored baseline is not changed.

**Tasks and invoices (feature 4)**

17. `TASKS_URL` returning `{"value": 7}` → `open_tasks` `ok`, `value: 7`, `unit: null`. `INVOICES_URL` returning
    `{"value": 1250.5, "unit": "EUR"}` → `invoices_today` `ok`, `value: 1250.5`, `unit: "EUR"`.
18. Each of these makes the tile `error` with `value: null` and a non-empty `detail`: HTTP 404, body not JSON,
    missing `value`, `value` a string, `value` a boolean (`true` must not count as 1), `value` NaN/Infinity, a
    timeout (`httpx.TimeoutException` raised by the mock).

**Stale state (features 1, 2, 4)**

19. A source that succeeded (tasks `value: 7` at 10:00) then fails (at 10:01, cache expired) returns
    `status: "stale"`, `value: 7`, `updated_at` = the 10:00 timestamp, `detail` = the error. When it succeeds again
    the status returns to `ok`.

**Panel page (feature 5)**

20. `GET /` returns 200 with `content-type` starting `text/html` and the contents of `static/panel.html`.
21. The HTML contains no `type="module"`, and the page's script is ES5-safe: the text inside its `<script>` element(s) contains none of `import `, `export `, `=>`, `let `,
    `const `, `` ` ``, `async `, `await `, `?.`, `??`, `globalThis`, `class `. (Test does plain substring checks.)
22. The page is self-contained: no `src=` or `href=` pointing at `http://`, `https://` or `//`; no `<link rel=
    "stylesheet"`; no `<script src`.
23. The page contains `/api/summary`, `visibilitychange`, `online`, `wakeLock`, `localStorage`, `XMLHttpRequest`, and
    `<meta name="viewport"`; it contains an element id for each of the five tile keys (`id="tile-clicks_today"`
    etc.), a `id="age"` element for "updated HH:MM" and a `id="banner"` element for STALE/OFFLINE.
24. The page has `@media (orientation: portrait)` and `@media (orientation: landscape)` rules (layout from CSS alone).

**LAN safety (feature 6)**

25. With `PANEL_TOKEN=s3cret`: `/api/summary` without a token → 401; with `?token=wrong` → 401; with `?token=s3cret`
    → 200; with header `X-Panel-Token: s3cret` → 200. `/` and `/health` → 200 without a token. Comparison uses
    `secrets.compare_digest`.
26. Cache: two `/api/summary` calls 10 s apart (fake clock) make exactly one round of upstream requests and return the
    same `generated_at`; a third call 16 s after the first fetches again. `PANEL_CACHE_SECONDS=0` disables the cache.
27. Invalid `PANEL_TZ` (`Mars/Olympus`) → `create_app(Settings(...))` raises `ValueError` whose message contains
    `PANEL_TZ`.

**Docs**

28. README.md replaces the template text: what it is; env variable table; how to run on the LAN; phone setup (open the
    URL, add to home screen, `?token=` once if a token is set, Developer options → "Stay awake while charging" or
    Fully Kiosk, why Wake Lock only works over HTTPS); a plain statement that no tasks or invoices API exists yet and
    the JSON shape a future one must return.

## Check in a browser (manual, does not block the build)

These need a real browser or the old phone. Note the result in TESTS.md if done; the build is complete without them.

- B1. Desktop Chrome at `http://localhost:8000/` with a running shortlinks-api: numbers show, and changing a click count
  updates only that number on the next poll (no full-page flash).
- B2. Stop shortlinks-api: within `stale_after_seconds` the tiles show STALE with the last value; stop the panel server
  too: the banner shows OFFLINE and "updated HH:MM" stops advancing; restart: it recovers without a touch.
- B3. DevTools device mode, rotate portrait/landscape: everything readable, no scrollbars.
- B4. On an Android 5-7 phone (if one is in the drawer): page renders, not blank; screen stays on with "Stay awake while
  charging".

## Page behaviour the builder must implement (checked by B1-B4, written here so it isn't guessed)

- Poll `/api/summary` every `poll_seconds` from the response (30 s before the first answer). On failure retry after
  5, 10, 20, 40, then every 60 s. Fetch immediately on `visibilitychange` (to visible) and `online`.
- `id="age"` shows "updated HH:MM" from `generated_at`'s local time **as sent by the server** (string slice, not the
  phone clock). If no successful response for `stale_after_seconds` (measured with the phone's monotonic-ish
  `Date.now()` difference, which is fine for a duration), `id="banner"` shows OFFLINE; any tile with `status: "stale"`
  shows a STALE mark; `error` shows "—" and the detail in small text; `not_configured` shows "not connected".
- Only write `textContent` when the new text differs. Never rebuild the DOM.
- Token: read `?token=` from the URL once, store in `localStorage`, send as `X-Panel-Token` header.
- Wake Lock: if `navigator.wakeLock` exists, request it and re-request on `visibilitychange`; ignore errors.
- `location.reload()` once every 6 hours to recover from WebView memory leaks.

## Builder task list

1. Remove the template's items code and tests; add `httpx`, `tzdata` to runtime deps; add `panel.db` to `.gitignore`.
2. `settings.py` (`Settings`, `from_env`, tz validation) and `models.py` (`Tile`, `TileItem`, `Summary` with the exact
   contract above).
3. `sources.py`: a `Source` protocol `fetch(now) -> SourceResult`, `ShortlinksSource` (paging, dedupe, page cap, top 3),
   `JsonValueSource` (tasks, invoices; strict number validation, 5 s timeout). One shared `httpx.Client` built from the
   injected transport.
4. `baseline.py`: SQLite table `baselines(day TEXT PRIMARY KEY, total INTEGER, taken_at TEXT)`; the day/late/reset rules
   of AC 11-16. Plain functions, unit-tested without HTTP.
5. `main.py`: `create_app` factory, `/health`, `/api/summary` (stale memory, cache, token), `/` serving the page.
   `response_model` on every JSON route.
6. `static/panel.html` per "Page behaviour" above.
7. Tests: `tests/test_summary.py`, `tests/test_shortlinks.py`, `tests/test_baseline.py`, `tests/test_json_sources.py`,
   `tests/test_page.py`, `tests/test_auth_cache.py`, covering AC 3-27. Then README (AC 28). Run lint and tests.

## Out of scope

- A tasks or invoices backend, or changes to `shortlinks-api` (no new endpoints, no CORS there).
- An Android app, APK, adb setup, or a desktop companion agent.
- Touch controls, a widget/layout editor, more than the five tiles, charts or history graphs.
- HTTPS termination, user accounts, or anything beyond the single optional token.
- WebSockets/SSE, push notifications, MQTT or Home Assistant integration.
- Browser automation tests (Playwright etc.) or a JS test runner; the page is checked by AC 20-24 plus the manual list.
- Night dimming and pixel-shift burn-in protection (nice later; dark theme is enough for v1).
