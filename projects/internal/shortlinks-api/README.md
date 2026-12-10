# shortlinks-api

REST API for a URL shortener: create short links, redirect, and per-link click counts, stored in SQLite.

Customer: **internal** · Template: `api-fastapi` (Python FastAPI REST API)

There is no auth in v1: run it behind the internal network.

## Install, run, test

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m uvicorn shortlinks_api.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive OpenAPI UI.

| Task  | Command |
|-------|---------|
| Install | `python -m pip install -e ".[dev]"` |
| Lint  | `python -m ruff check .` |
| Build check | `python -m ruff check . && python -m compileall -q src` |
| Test  | `python -m pytest -q` |
| Run   | `python -m uvicorn shortlinks_api.main:app --reload --port 8000` |

## Configuration

Both environment variables are optional.

| Variable | Default | Meaning |
|----------|---------|---------|
| `SHORTLINKS_DB_PATH` | `shortlinks.db` (working dir) | SQLite file; created on startup if missing |
| `SHORTLINKS_BASE_URL` | the request's base URL | Public base used to build `short_url`, e.g. `https://go.internal` |

## Endpoints

Link JSON: `{"code", "url", "short_url", "clicks", "created_at", "last_clicked_at"}` (timestamps are ISO-8601 UTC).

| Method | Path | Result |
|--------|------|--------|
| GET | `/health` | `200 {"status": "ok", "version": "0.1.0"}` |
| POST | `/links` | `201` Link. Body `{"url": "https://...", "code": "optional-slug"}`. `409` if the code is taken, `422` if invalid |
| GET | `/links?limit=50&offset=0` | `200` list of Links, newest first (`limit` 1-100) |
| GET | `/links/{code}` | `200` Link with click stats (does not count a click), or `404` |
| DELETE | `/links/{code}` | `204`, or `404` |
| GET | `/{code}` | `302` redirect to the URL and counts one click, or `404` |

Rules: `url` must be http/https and at most 2048 chars. A custom `code` is 3-32 chars of
`A-Z a-z 0-9 _ -`, case-sensitive, and cannot be `links`, `health`, `docs`, `redoc` or
`openapi.json`. Without `code` a random 7-character base62 code is generated.
Redirects are `302` (not `301`) so browsers don't cache them and skip the click count.

`HEAD` works on `/health`, `/docs`, `/redoc`, `/openapi.json` (200) and on `/{code}` (302, no
click counted). `HEAD /links` returns `405` with `Allow: GET, POST`. Request bodies containing
`NaN`, `Infinity` or out-of-range numbers such as `1e999` are rejected with `422`.

### curl examples

```sh
curl http://localhost:8000/health
curl -X POST http://localhost:8000/links -H "content-type: application/json" \
     -d '{"url": "https://example.com/some/long/path", "code": "docs-home"}'
curl -i http://localhost:8000/docs-home          # 302, Location: https://example.com/some/long/path
curl http://localhost:8000/links/docs-home       # click count and last_clicked_at
curl "http://localhost:8000/links?limit=10&offset=0"
curl -X DELETE http://localhost:8000/links/docs-home
```

## Layout

```
src/shortlinks_api/main.py    # create_app(): routes, config, redirect catch-all (declared last)
src/shortlinks_api/models.py  # Pydantic request/response models and validation
src/shortlinks_api/store.py   # LinkRepository: the only module that touches sqlite3
tests/test_api.py             # endpoint tests (fresh temp-file DB per test)
tests/test_store.py           # repository tests
tests/test_acceptance.py      # QA: acceptance criteria 1-18 from SPEC.md
tests/test_qa_*.py, tests/test_fixes_round3.py  # QA regression tests for review findings
```

Project records: `SPEC.md` (requirements), `TESTS.md` (QA results), `REVIEW.md` (code review),
`FIXES.md` (fix log), `GATES.md` (gate runs).

## Test and review results

**Tests (TESTS.md, QA round 4):** `ruff` clean and **185 tests passed**. All 18 acceptance criteria
in SPEC.md pass. They cover creation, validation (422), 409 on a duplicate code, redirects and click
counting, 20 concurrent clicks counted exactly, pagination, delete, and persistence across restarts.
A live uvicorn smoke test gave 0 tracebacks and 0 responses with status 500. Release check on
2026-12-09: the install, lint and test commands above all exit 0 (185 passed), and a live run
answered health, create (201), redirect (302), stats (`clicks: 1`) and delete (204) as documented.

**Review (REVIEW.md, round 4): no blocking issues.** All issues from earlier rounds are fixed,
including a 500 on non-finite JSON numbers and 404s on `HEAD`. All SQL is parameterized and
clicks are counted atomically. These minor issues are still open:

- `HEAD /links/{code}` returns `405` (GET works).
- Some URLs that cannot be followed are accepted, e.g. `https://example.com:0/` and `https://a..b/`.
- A request in the shutdown window can open a SQLite connection that is never closed.
- Unicode whitespace at either end of `url` is trimmed without warning.
- Starlette's own 405 responses list only one method in `Allow` (e.g. `PUT /links` gives `Allow: POST`).
