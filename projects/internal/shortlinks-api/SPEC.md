# SPEC: shortlinks-api

Customer: `internal` · Template: `api-fastapi` · Owner of plan: Atlas · Builder: Bolt · QA: Sentinel

## What it is

shortlinks-api is a small REST API for a URL shortener used by internal teams and tools. A caller
posts a long `http(s)` URL and gets back a short code (random, or a custom slug they choose).
Anyone who opens `/{code}` is redirected to the original URL, and every redirect increments that
link's click count. Callers can look up a link with its click count and last-click time, list
links, and delete them. Data lives in a single SQLite file, so links and counts survive a restart
without any database server. There are no user accounts or auth in v1; it is meant to run behind
the internal network.

Inputs: no `RESEARCH.md` or `REVERSE.md` exists for this job. The plan is based on the job
description and the `api-fastapi` scaffold already in this folder (`ItemStore` in-memory store,
`client` test fixture, ruff + pytest CI). The guidance in `AGENTS.md` ("replace `ItemStore` with a
SQLite repository, keep the interface so tests only need a fixture change") shapes Feature 4.

## Stack and how it runs

- Python >= 3.11, FastAPI, Pydantic v2, stdlib `sqlite3` (no ORM, no new runtime deps).
- Install: `python -m pip install -e ".[dev]"` (in a `.venv`)
- Lint/build: `python -m ruff check . && python -m compileall -q src`
- Test: `python -m pytest -q`
- Run: `python -m uvicorn shortlinks_api.main:app --reload --port 8000`
- Config (environment variables, both optional):
  - `SHORTLINKS_DB_PATH`: SQLite file path. Default `shortlinks.db` in the working directory.
  - `SHORTLINKS_BASE_URL`: public base for `short_url` (e.g. `https://go.internal`). Default: the
    request's own base URL.
- CI: the existing `.github/workflows/internal-shortlinks-api.yml` (repo root) runs lint and tests.

## Data model

Table `links`:

| column            | type    | notes                                             |
|-------------------|---------|---------------------------------------------------|
| `code`            | TEXT PK | 3-32 chars, `[A-Za-z0-9_-]`, case-sensitive       |
| `url`             | TEXT    | target URL, http/https only, <= 2048 chars        |
| `clicks`          | INTEGER | default 0                                         |
| `created_at`      | TEXT    | ISO-8601 UTC                                      |
| `last_clicked_at` | TEXT    | ISO-8601 UTC or NULL                              |

API representation (`Link`): `{code, url, short_url, clicks, created_at, last_clicked_at}`.

## Features

1. **Create short link**: `POST /links` with `{"url": "...", "code": "optional-slug"}`. Without
   `code` the server generates a random 7-character base62 code (retries on collision). Returns
   `201` with the `Link`. A custom code already in use returns `409`. Invalid URL or code returns
   `422`. Codes that collide with API routes (`links`, `health`, `docs`, `redoc`, `openapi.json`)
   are rejected with `422`.
2. **Redirect and count clicks**: `GET /{code}` responds `302 Found` with `Location: <url>` and
   atomically increments `clicks` (single `UPDATE ... SET clicks = clicks + 1`) and sets
   `last_clicked_at`. Unknown code returns `404` JSON. 302 (not 301) so browsers don't cache the
   redirect and skip counting.
3. **Inspect, list and delete links**: `GET /links/{code}` returns the `Link` (including clicks)
   without counting a click. `GET /links` returns links newest first, with `limit` (1-100,
   default 50) and `offset` (>= 0, default 0) query params. `DELETE /links/{code}` returns `204`,
   or `404` if unknown.
4. **SQLite persistence**: a `LinkRepository` class (in `store.py`, replacing `ItemStore`) owns
   all SQL, creates the table on startup if missing, and is the only module that touches
   `sqlite3`. Handlers stay thin. Data survives process restart. Tests use a temp-file DB per test.
5. **Health and docs**: keep `GET /health` → `{"status": "ok", "version": ...}`; OpenAPI docs at
   `/docs` list every route with response models and status codes. Remove the template `/items`
   routes.

## Acceptance criteria

Run each with a fresh database unless stated. "Link JSON" means an object with exactly the keys
`code, url, short_url, clicks, created_at, last_clicked_at`.

1. `python -m pip install -e ".[dev]"` succeeds; `python -m ruff check .` exits 0;
   `python -m pytest -q` exits 0.
2. `GET /health` returns `200` and `{"status": "ok", "version": "0.1.0"}`.
3. `POST /links {"url": "https://example.com/a"}` returns `201` with Link JSON; `code` matches
   `^[A-Za-z0-9]{7}$`, `clicks` is `0`, `last_clicked_at` is `null`.
4. `short_url` equals `<base>/<code>`, where `<base>` is `SHORTLINKS_BASE_URL` when set (no double
   slash if it ends with `/`), otherwise the request base URL (e.g. `http://testserver/<code>`).
5. `POST /links {"url": "https://example.com", "code": "docs-home"}` returns `201` with
   `code == "docs-home"`.
6. Repeating criterion 5 with the same `code` returns `409`.
7. Each of these returns `422`: missing `url`; `url` = `"not a url"`; `url` =
   `"ftp://example.com"`; `url` longer than 2048 chars; `code` = `"ab"` (too short); `code` of 33
   chars; `code` = `"bad code!"`; `code` = `"links"`; `code` = `"health"`.
8. Creating 50 links without `code` yields 50 distinct codes.
9. `GET /{code}` for an existing link returns `302` with `Location` equal to the stored URL
   (test client with `follow_redirects=False`).
10. After 3 calls to `GET /{code}`, `GET /links/{code}` shows `clicks == 3` and a non-null
    `last_clicked_at`; another link's `clicks` is still `0`.
11. `GET /links/{code}` does not change `clicks` (call it twice; count unchanged).
12. `GET /nope123` and `GET /links/nope123` return `404` with a JSON `detail`.
13. `GET /links` returns a list of Link JSON, newest first; `?limit=1&offset=1` returns only the
    second-newest; `?limit=0` and `?limit=101` return `422`.
14. `DELETE /links/{code}` returns `204`; afterwards `GET /{code}` and `GET /links/{code}` return
    `404`; a second `DELETE` returns `404`.
15. Persistence: with `SHORTLINKS_DB_PATH` pointing to a temp file, create a link and click it
    once, build a new app/repository instance on the same file, and `GET /links/{code}` still
    returns the link with `clicks == 1`.
16. Concurrency: 20 concurrent `GET /{code}` requests (threads) leave `clicks == 20`.
17. `/items` routes are gone (`GET /items` returns `404`); `/docs` returns `200`; the OpenAPI
    schema contains `POST /links`, `GET /links`, `GET /links/{code}`, `DELETE /links/{code}`,
    `GET /{code}`, `GET /health`.
18. No secrets or `.db` files are committed (`*.db` is in `.gitignore`); README documents run
    command, env vars and endpoints with one curl example each.

## Tasks

| # | Task | Owner | Done when |
|---|------|-------|-----------|
| 1 | Models: `LinkCreate` (url as `AnyHttpUrl` with http/https + length check, optional `code` with pattern/length/reserved-word validator) and `Link` in `models.py`; delete `Item*`. | Bolt | AC 7 passes in tests |
| 2 | `LinkRepository` in `store.py` on `sqlite3`: `init_schema`, `create`, `get`, `list(limit, offset)`, `delete`, `record_click` (atomic UPDATE, returns URL or None); code generator with collision retry; `check_same_thread=False` + a lock or per-call connections. | Bolt | AC 8, 15, 16 pass |
| 3 | Routes in `main.py`: `/health`, `/links` CRUD, then the `GET /{code}` catch-all declared **last**; config from env (`SHORTLINKS_DB_PATH`, `SHORTLINKS_BASE_URL`); repository via a module-level instance or FastAPI dependency the fixture can swap. | Bolt | AC 2-6, 9-14, 17 pass |
| 4 | Tests: rewrite `tests/test_api.py` so the `client` fixture uses a `tmp_path` DB; one test per AC 2-17. Add `*.db` to `.gitignore`. | Bolt | `pytest -q` and `ruff check .` exit 0 (AC 1) |
| 5 | README: purpose, install/run, env vars, endpoint table, curl examples. | Herald | AC 18 |
| 6 | Review the branch against this spec: run lint/tests, start uvicorn, curl create → redirect → stats. | Sentinel | AC 1-18 checked off; CI green on PR |
