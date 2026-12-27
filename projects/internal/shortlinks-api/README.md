# shortlinks-api

REST API for a URL shortener: create short links, redirect, and per-link click counts, stored in SQLite.

Customer: **internal** · Template: `api-fastapi` (Python FastAPI REST API)

There is no auth in v1: run it behind the internal network.

## Install, run, test

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m uvicorn shortlinks_api.main:app --http httptools --reload --port 8000
```

Open http://localhost:8000/docs for the interactive OpenAPI UI.

| Task  | Command |
|-------|---------|
| Install | `python -m pip install -e ".[dev]"` |
| Lint  | `python -m ruff check .` |
| Build check | `python -m ruff check . && python -m compileall -q src` |
| Test  | `python -m pytest -q` |
| Run   | `python -m uvicorn shortlinks_api.main:app --http httptools --reload --port 8000` |

## Configuration

Both environment variables are optional.

| Variable | Default | Meaning |
|----------|---------|---------|
| `SHORTLINKS_DB_PATH` | `shortlinks.db` (working dir) | SQLite file; created on startup if missing |
| `SHORTLINKS_BASE_URL` | the request's base URL | Public base used to build `short_url`, e.g. `https://go.internal` |

## Wire hardening

**Parser pinned to httptools.** The run command passes `--http httptools`, and `httptools` is a
direct dependency (not `uvicorn[standard]`). With plain `uvicorn`, `--http auto` falls back to
h11, which accepts a bare-LF line ending, an obs-folded header, malformed chunk lines, and
`Content-Length` together with `Transfer-Encoding` on a connection it keeps open (RFC 9112 §6.3
says close). Those gaps are inside the parser, where no middleware can fix them. The shipped
parser is the constant `HTTP_PARSER` in `src/shortlinks_api/main.py`.

**Host guard.** `HostGuardMiddleware` (`src/shortlinks_api/hostguard.py`, pure ASGI) answers
`400 {"detail":"invalid or missing Host header"}` with `connection: close`, without running any
route, for an HTTP/1.1 request that has no `Host`, more than one `Host`, or a `Host` that is not
`uri-host[:port]` (for example `evil.example/abc?x=`, `x@evil.example`, `a b`, `[::1`,
`good:99999`, or non-ASCII). An empty `Host`, IPv6 literals such as `[::1]:8000`, and HTTP/1.0
requests without `Host` are allowed, as RFC 9112 §3.2 permits.

**Conformance test.** `tests/test_wire.py` starts the real app under uvicorn on a free port for
both parsers and sends 21 hand-written raw requests. For each one it pins the status codes and
whether the connection was closed. If an upgrade loosens parsing, the test fails. A well-formed
chunk extension (`2;foo=bar`) is legal under RFC 9112 §7.1.1, so it is not rejected: httptools
ignores it and the body reaches validation (pinned as `422`). Malformed extensions (a control
byte, or `2;` with nothing after it) are pinned as `400`. Run only these tests with:

```sh
python -m pytest -q tests/test_wire.py
```

> **Warning:** `SHORTLINKS_BASE_URL must be set` in any deployment reachable by untrusted
> clients. Without it, `short_url` is built from the client's `Host` header. The guard rejects
> malformed hosts but does not decide which hosts are trusted.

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
src/shortlinks_api/hostguard.py  # HostGuardMiddleware + is_valid_host (RFC 9112 §3.2)
tests/test_api.py             # endpoint tests (fresh temp-file DB per test)
tests/test_store.py           # repository tests
tests/test_hostguard.py       # is_valid_host table, guard via TestClient and raw ASGI scopes
tests/test_wire.py            # raw-socket conformance table under uvicorn (httptools and h11)
tests/test_acceptance_wire.py # QA: wire-hardening acceptance criteria 1-18, independent socket client
tests/test_acceptance.py      # QA: acceptance criteria 1-18 from SPEC.md
tests/test_qa_*.py, tests/test_fixes_round3.py  # QA regression tests for review findings
```

Project records: `SPEC.md` (requirements), `TESTS.md` (QA results), `REVIEW.md` (code review),
`FIXES.md` (fix log), `GATES.md` (gate runs).

## Test and review results

### Wire hardening (2026-12-27)

**Release check (Herald, Python 3.14.0, Windows).** I ran these commands myself after the
final edit:

- Fresh install in a new venv, in a copy of the project with no `.venv` and no `.factory/`:
  `pip install -e ".[dev]"` exits 0 and installs httptools 0.9.0 and uvicorn 0.58.0.
  `ruff check . && compileall -q src` exits 0. `pytest -q` gives **325 passed, 6 skipped**.
- In the project worktree `.venv` (uvicorn 0.56.0), the same commands give **326 passed,
  5 skipped**. `pytest -q tests/test_wire.py` gives 46 passed in 9 s.
- The 5 skips in both runs are expected. Four are spot-check rows in `test_acceptance_wire.py`
  that are pinned only for httptools (`chunk_ext`, `empty_host`, `lower_host_dup`, `host_ctl`
  under h11). The fifth is AC 15, which only runs for the shipped parser. The clean copy adds a
  sixth: the `.factory/project.json` check skips because that folder is gitignored and absent in
  a fresh checkout or CI.
- Live run with the documented command (`uvicorn ... --http httptools`) and raw sockets:
  - A request with no `Host` gets `400 {"detail":"invalid or missing Host header"}` (it was a
    404 before this change).
  - `GET /health` with `Host: a` gets 200.
  - A chunked POST with `2;foo=bar` gets 422 from validation, as pinned.
- Under Python 3.14, pytest shows a harmless `SyntaxWarning` for `"\w"` in a string literal at
  `tests/test_api.py:276`. It comes from the v1 tests, and that test still passes.

**Tests (TESTS.md, Sentinel).** All 18 wire-hardening acceptance criteria pass. QA added
`tests/test_acceptance_wire.py` (59 tests) with its own socket client and uvicorn fixture, and
modified no existing test file.

The builder's break-it check (mutations a-e) turned at least one test red for every mutation.
Mutation b (switching the parser to h11) was green at first. `test_wire.py` was fixed to read
`HTTP_PARSER`, and the re-run gave 29 failed.

QA's own mutation pass (m1-m6) was also all red. One gap was found that way: allowing port 65536
was caught only by QA's test, not by the builder's tests.

**Review (REVIEW.md, Sentinel): no blocking issues.** Items left for later:

- `[fe80::1%eth0]` (an IPv6 zone ID written raw, not as `%25`) is accepted as a valid Host.
  This is harmless for a syntax guard.
- IPvFuture literals (`[v1.x]`) are rejected, as the spec asks.
- Ports with leading zeros (`a:00080`) are accepted, which RFC 3986 allows.
- The guard sends its 400 without reading the request body. That is safe here because uvicorn
  closes the connection (pinned by the wire tests). It would need another look behind a server
  that doesn't close.
- `.factory/project.json` is gitignored, so its `--http httptools` run command is local to this
  worktree. The factory's project writer has to set the flag for the shipped copy.

### Earlier rounds (v1)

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
