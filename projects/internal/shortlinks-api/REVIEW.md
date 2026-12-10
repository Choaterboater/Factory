PASS

# REVIEW: shortlinks-api, round 4 (Reviewer: Sentinel, 2026-12-09)

Scope: `src/shortlinks_api/{main,models,store}.py` after FIXES.md round 3, checked against SPEC.md.
Versions: fastapi 0.166.0, starlette 1.10.0, pydantic 2.14.4, Python 3.14.

## What I checked

- `ruff check .`: `All checks passed!`
- `pytest -q -W error::SyntaxWarning`: 185 passed.
- I wrote one probe script in TestClient (`raise_server_exceptions=False`), kept outside the repo. No request returned 500.
- Bodies with non-finite numbers all return 422 with strict JSON, and the bad value is written as `"nan"`, `"inf"` or `"-inf"`:
  - `{"url": NaN}`, `{"url": 1e999}`, `{"url": -Infinity}`
  - `{"url": [NaN, {"a": Infinity}]}` (nested)
  - `{"<lone surrogate>": NaN}` (surrogate key mixed with NaN)
  - Bare `NaN` and `[NaN]` bodies
  - An extra field `"x": NaN` next to a bad code
  - `code: 1e999`
- Normal numbers in error output are unchanged: `1e308` is written as `1e+308`, `-0.0` as `-0.0`, and a 4,000-digit integer is echoed as an integer. A 5,000-digit integer returns 400 (the parse error from Python's int-digit limit), not a 500.
- HEAD and the methods FastAPI adds itself:
  - `HEAD /health` returns 200.
  - `HEAD /links` returns 405 with `Allow: GET, POST`.
  - `HEAD /docs`, `/redoc` and `/openapi.json` return 200.
  - `HEAD /Links` and `HEAD /HEALTH` return 404. Codes are case-sensitive, so this is correct.
  - `HEAD` on a link returns 302 and does not count a click.
  - `PUT`, `PATCH`, `DELETE`, `POST` and `OPTIONS` on `/health`, `DELETE /links` and `POST /abc` all return 405 with the right `Allow` header.
- Paths:
  - `/%ED%A0%80`, `/%00abc` and `/links/%FF` return 404 with JSON.
  - `/links/` returns 307 to `/links`.
  - `/` returns 404.
- Query parameters:
  - `limit=1e999`, `limit=NaN`, `offset=2**63` and an invalid-UTF-8 `limit` return 422.
  - `offset=2**63-1` returns 200 `[]`.
- URLs: for every accepted URL, the `Location` header equals the stored URL. I tried an IDN host, non-ASCII userinfo, a space in the path, an uppercase scheme, IPv6 and `%2F@` in userinfo. `javascript:` and an ideographic space in the host return 422.
- Codes: case-sensitive distinct codes (`abc`, `ABC`, `Abc`) can all be created. `___`, `---` and a 32-character code are accepted. `LINKS`, `Docs` and `abc\n` return 422.

## Round-3 findings: status

- **Item 1, non-finite numbers caused a 500: fixed.** `finite_json` in `main.py:40-53` is applied in `validation_error_handler` (`main.py:56-60`). `allow_nan=False` is still set, so output is always strict JSON.
- **Item 2, `HEAD /health` and `HEAD /links` returned 404: fixed.** `main.py:113-115` and `main.py:188-194`.

## Problems (none blocking)

1. **Minor: `HEAD /links/{code}` returns 405 (`Allow: GET`).** `HEAD /links` and `HEAD /{code}` both work, so this is inconsistent, but nothing in the spec requires it.
   - Where: `src/shortlinks_api/main.py:140`.
   - Fix (optional): add an `@app.head("/links/{code}")` that returns the same headers as `get_link`.
2. **Minor: some URLs that cannot be followed are accepted:** `https://example.com:0/` and `https://a..b/`. Their `Location` matches what was stored, so there is no crash and no redirect to a different host.
   - Where: `src/shortlinks_api/models.py:225-251` (`normalize_url`).
   - Fix (optional): reject port 0 and empty host labels.
3. **Minor: a request after shutdown can reopen a connection that is never closed.** The lifespan sets `app.state.repo = None` on shutdown (`main.py:81-82`). A late request then makes `get_repo` (`main.py:97-100`) build a new `LinkRepository`, and nothing closes it. Under uvicorn this only happens in the shutdown window.
   - Fix (optional): set a "closed" flag on shutdown and return 503 instead of reopening.
4. **Note: a stray U+2028 or other Unicode whitespace at either end of `url` is removed silently** (`str.strip()`, `models.py:231`). For example, `https://example.com/ ` is stored as `https://example.com/`. This is harmless and consistent with how leading and trailing whitespace is already trimmed.

SPEC.md is fully implemented:
- AC 1-18 are all met.
- `LinkRepository` is the only module that uses `sqlite3`, and all SQL is parameterized.
- Clicks are counted atomically with `BEGIN IMMEDIATE` and `clicks = clicks + 1`, under a lock.
- The GET and HEAD catch-alls are declared last.
- `*.db` and SQLite's side files are in `.gitignore`.
