# shop-status-panel

Turns a spare Android phone or tablet into an always-on desk display of the shop's numbers:

- **Clicks today**, **Total clicks** and **Top links** (top 3 by clicks) from our `shortlinks-api`
- **Open tasks** and **Invoices today** from optional JSON URLs (see below: no such APIs exist yet)

A small FastAPI server collects the numbers and serves one plain HTML page. The phone installs nothing: it opens one
URL. The page is hand-written ES5 with no external files, so it also renders on old Android 5-7 WebViews.

The panel never shows a made-up or silently old number. Each tile is one of:

| Status | On the panel | Meaning |
|---|---|---|
| `ok` | the number | fetched on this refresh |
| `stale` | the last good number, a **STALE** mark and the error | the source failed now but worked earlier |
| `error` | `—` and the error in small text | the source has never worked since the server started |
| `not_configured` | "not connected" | the source's URL is not set |

If the page can't reach the server for 2 minutes, the top bar shows **OFFLINE**. "updated HH:MM" is the server's time
of the last good answer.

## Install

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Run

```bash
# PowerShell: $env:SHORTLINKS_API_URL="http://127.0.0.1:8001"; $env:PANEL_TZ="Europe/Berlin"
export SHORTLINKS_API_URL=http://127.0.0.1:8001
export PANEL_TZ=Europe/Berlin
python -m uvicorn shop_status_panel.main:app --host 0.0.0.0 --port 8000
```

Then open `http://<pc-ip>:8000/` on the phone (find the PC's LAN address with `ipconfig` or `ip addr`). `--host
0.0.0.0` makes the server reachable from the LAN; allow port 8000 in the PC's firewall if the phone can't connect.

For local development: `python -m uvicorn shop_status_panel.main:app --reload --port 8000`.

## Test and lint

```bash
python -m ruff check .
python -m compileall -q src
python -m pytest -q
```

Tests never touch the network: upstreams are mocked with `httpx.MockTransport`, time with a fake clock.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `SHORTLINKS_API_URL` | unset | Base URL of shortlinks-api, e.g. `http://127.0.0.1:8001`. Unset: the three shortlinks tiles show "not connected". |
| `TASKS_URL` | unset | URL returning `{"value": <number>}` for open tasks. |
| `INVOICES_URL` | unset | URL returning `{"value": <number>, "unit": "EUR"}` (`unit` optional) for today's invoices. |
| `PANEL_TZ` | `UTC` | IANA time zone that defines "today", e.g. `Europe/Berlin`. An unknown name stops the server at startup. |
| `PANEL_DB_PATH` | `panel.db` | SQLite file that stores the daily click baseline. |
| `PANEL_TOKEN` | unset | If set, `/api/summary` requires this token (`?token=` or `X-Panel-Token` header). |
| `PANEL_CACHE_SECONDS` | `15` | How long one summary is reused, so several panels don't hammer shortlinks-api. `0` disables the cache. |

## How "clicks today" works

shortlinks-api only stores a cumulative click count per link. The server adds them up and, on the first successful
fetch of each local day (`PANEL_TZ`), saves that total as the day's baseline in SQLite. Clicks today = current total
minus baseline. Baselines survive restarts.

- If the first fetch of the day happened more than 15 minutes after midnight (the server was off overnight), the tile
  says **since HH:MM** so you know it doesn't cover the whole day.
- If the total drops below the baseline (a link was deleted), the baseline is reset to the current total and the tile
  says **since HH:MM** of the reset.

The server pages through `GET /links?limit=100&offset=N` until a short page and counts each `code` once, because a link
created mid-paging shifts later pages by one. It gives up after 1000 pages (100,000 links).

## Phone setup

1. Plug the phone in and connect it to the shop Wi-Fi.
2. Open `http://<pc-ip>:8000/` in Chrome. If `PANEL_TOKEN` is set, open `http://<pc-ip>:8000/?token=<token>` **once**:
   the page saves the token on the phone (`localStorage`), removes it from the address bar and sends it as a header
   from then on.
3. Chrome menu → **Add to Home screen**, then start the panel from that icon for a full-screen view. Portrait and
   landscape both work.
4. Keep the screen on: Settings → About phone → tap "Build number" 7 times → Developer options → **Stay awake while
   charging**. Or use a kiosk browser such as Fully Kiosk Browser.

The page also asks for a Screen Wake Lock, but browsers only allow that on HTTPS pages (or `localhost`). On a plain
`http://<pc-ip>` LAN address the request is refused silently, so rely on "Stay awake while charging".

The page polls every 30 s, retries after 5, 10, 20, 40 and then every 60 s when the server is unreachable, refreshes
at once when the screen wakes up or the network comes back, and reloads itself every 6 hours so old WebViews don't
run out of memory.

## Tasks and invoices: no API exists yet

There is no tasks API and no invoices API in the factory yet, so these tiles show "not connected" until one exists.
Any future service (or a static JSON file on a web server) can feed them by returning, with HTTP 200:

```json
{"value": 7}
```

```json
{"value": 1250.5, "unit": "EUR"}
```

`value` must be a real JSON number (not a string, not `true`/`false`, not NaN/Infinity); `unit` is an optional string.
Anything else, a non-200 status or no answer within 5 s makes the tile show an error instead of a number.

## API

- `GET /` — the panel page
- `GET /api/summary` — all five tiles as JSON (needs the token if `PANEL_TOKEN` is set)
- `GET /health` — `{"status": "ok", "version": "..."}` (never needs a token)
- `GET /docs` — OpenAPI docs

## Security notes

- The token is a simple shared secret for a trusted LAN, not a login. Anyone on the network can read it in transit
  over plain HTTP.
- Uvicorn's access log records URLs, so opening the page with `?token=` writes the token to the server log once. After
  that the page sends it as a header.

## Test results

Run on Windows 11 with the Python venv, after the final README edit:

| Command | Result |
|---|---|
| `python -m pip install -e ".[dev]"` | exit 0 |
| `python -m ruff check .` | `All checks passed!` |
| `python -m compileall -q src` | exit 0 |
| `python -m pytest -q` | `142 passed, 1 warning` in about 3 s (the warning is Starlette's TestClient/httpx deprecation notice) |
| `uvicorn` with no sources set | `/health` → `{"status":"ok","version":"0.1.0"}`, `/api/summary` → five `not_configured` tiles, `/` → `text/html` |

The 142 tests are the builder's 61 plus 81 acceptance tests (`tests/test_acceptance.py`) that check all 28
acceptance criteria in SPEC.md (see TESTS.md). Eight planted bugs (dedupe removed, `true` accepted as a number, UTC
instead of `PANEL_TZ`, no stale state, and others) were all caught. The review (REVIEW.md) found no problems. It also ran
the panel against the real `shortlinks-api` code: token checks, clicks today/total, top links and the `stale` state
when shortlinks-api was stopped all behaved as described above.

Not checked yet: the page on a real Android 5-7 phone, and the STALE/OFFLINE marks in a live browser (the server side
of both is tested). CI (`.github/workflows/internal-shop-status-panel.yml`) runs the same lint and test commands on
the pull request.

## Known limits

From the review; each was checked against the code.

- **Slow shortlinks-api blocks every panel.** One summary fetch holds a lock while paging (`panel.py:67-73`), and each
  page may take up to 5 s. While a slow fetch runs, every panel waits; the page gives up after 20 s and shows OFFLINE
  until the server answers again. There is no total time limit for one fetch yet.
- **`?token=` is written to the access log once.** Uvicorn logs the first request's URL with the token in it. After
  that the page sends the token as the `X-Panel-Token` header. Treat the server log as containing the token, or run
  uvicorn with `--no-access-log`.
- **No `localStorage`, no token after 6 hours.** If the browser blocks `localStorage` (some private or locked-down
  WebViews), the token only lives in memory; the 6-hour self-reload then loses it and the panel shows 401. Open the
  `?token=` URL again, or use a browser that allows storage.
- **"since HH:MM" can be off on DST-change days.** The 15-minute "late baseline" check uses wall-clock time
  (`baseline.py:40`), so around 02:00 on a DST-change day the label may appear or not when it shouldn't. The click
  count itself is not affected.
- **Stale tiles have no age limit.** A tile stays `stale` with its last good number for as long as the source is down.
  It shows the STALE mark, but not when that number was fetched (`updated_at` is only in the JSON).
