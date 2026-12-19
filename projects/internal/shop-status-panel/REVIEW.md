PASS

# REVIEW: shop-status-panel (Sentinel, 2026-12-19)

Reviewed against SPEC.md. I read every module in `src/shop_status_panel/` (`settings.py`, `sources.py`,
`baseline.py`, `panel.py`, `models.py`, `main.py`, `static/panel.html`) and checked README.md for AC 28.
I did not change any code.

## What I ran

| Check | Result |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m compileall -q src` | exit 0 |
| `python -m pytest -q` | `142 passed, 1 warning` (Starlette's httpx deprecation notice) |
| Live: real `shortlinks-api` (port 8771) + panel (port 8772, `PANEL_TZ=Europe/Berlin`, `PANEL_TOKEN=s3cret`, cache 0) | see below |

Live run against the real `shortlinks-api` code (not a mock):
- No token → 401. `?token=s3cret` → 200. `X-Panel-Token` header → 200. `/` → 200 `text/html`.
- 3 links, 3 clicks: `clicks_total=3`, `clicks_today=0` with `detail "since 07:13"` (late first baseline, as
  AC 12 requires), `top_links` lists one item and leaves out the links with 0 clicks.
- 3 more clicks: `clicks_today=3`, `clicks_total=6`, top links sorted by clicks (5, 1).
- shortlinks-api stopped: all three shortlinks tiles are `stale` with the last values, the old `updated_at` and
  `detail "shortlinks-api: cannot connect"`. The response is still 200.
- The real upstream's `Link` shape (`code`, `clicks`), its `limit<=100` cap and its `ORDER BY created_at DESC`
  match what `ShortlinksSource` expects.
- I stopped both servers afterwards by matching their command lines. No uvicorn processes are left.

## Problems

None. Each acceptance criterion is implemented for real, not faked:
- Paging de-duplicates by `code` and stops at the 1000-page cap (`sources.py:72-90`).
- The number check rejects bool, NaN and Infinity (`sources.py:100-103`).
- Baseline day, late and reset rules: `baseline.py:57-79`.
- Stale and error handling: `panel.py:107-129`. The baseline is left unchanged when the upstream fails, because
  `clicks_today` is only called after a successful fetch (`panel.py:148-153`).
- The token check uses `compare_digest` (`main.py:57`).
- The cache is honoured and `0` turns it off (`panel.py:69-72`).
- An invalid `PANEL_TZ` raises a `ValueError` that names the variable (`settings.py:49-56`).
- The page is ES5, has no external files, and only changes text that is different.

## Later

- `main.py:56` / uvicorn access log: `?token=` shows up in plain text in the access log. The page removes it from
  the URL after the first load, so only that first request is logged. Consider a log filter or a header-only token.
- `panel.py:67-73`: `summary()` holds the lock for the whole upstream fetch. A slow shortlinks-api (up to a 5 s
  timeout on each page, and up to 1000 pages) blocks every panel and leaves the cache unused during that time.
  You could add a total time limit for one fetch, or return the cached copy while a refresh runs.
- `panel.html:166-168`: if `localStorage` throws (some private or locked-down WebViews), the token only lives in
  memory. The URL has already been cleaned, so the 6-hour `location.reload()` loses the token and the panel then
  shows 401. Rare. You could keep `?token=` in the URL when storage fails.
- `baseline.py:40`: the "late" check takes the difference of two times in the same `ZoneInfo`, which uses
  clock time. On a DST-change day the 15-minute rule can be off by an hour around 02:00. It only changes the
  `since` label, never the count.
- A tile can stay `stale` with no upper age limit. The page shows a STALE mark but not the tile's own
  `updated_at`. Adding "as of HH:MM" to stale tiles would make old numbers easier to spot.
- `pytest` warns about Starlette's TestClient and httpx. Harmless for now.
