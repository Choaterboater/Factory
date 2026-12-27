# SPEC: shortlinks-api: raw-socket HTTP conformance tests and a Host guard

Owner of plan: Atlas. Builder: implement on top of the existing app. Keep every existing test
(185 passing on 2026-12-27) green and unchanged. The previous v1 spec is in git at `b73b8d9`.

## What it does and who it is for

shortlinks-api is our internal FastAPI URL shortener. This job hardens its HTTP edge. It
**chooses the parser explicitly** (httptools, not whatever uvicorn finds installed), adds a small
**pure-ASGI Host guard**, and adds **`tests/test_wire.py`**. That test starts the real app under
uvicorn on a free port and sends hand-written malformed requests over raw sockets. It pins the
status code, and whether the connection closes, for each one. A uvicorn, httptools or h11 upgrade
that loosens parsing then fails a test. The users are us: Sentinel and Bolt (the
`wire-refuse-list` skill says every HTTP service we ship gets this check, and this file becomes
the template), plus anyone who deploys the app behind a proxy. The method comes from
davidfowl/wirelab, which has **no licence**, so we take the method only. All vectors below are ours.

## Key facts from research (verified by Atlas on 2026-12-27, project venv)

- The project depends on plain `uvicorn`, so **httptools was not installed** and `--http auto`
  used **h11**. The job's numbers came from httptools. The two parsers fail in opposite ways
  (table below), so the test must name the parser it runs.
- TestClient bypasses the HTTP parser and always sends `Host: testserver`. Only a real socket
  can see these rows.
- `short_url_for()` reflects the Host header when `SHORTLINKS_BASE_URL` is unset (X41-2026-002
  / GHSA-86qp-5c8j-p5mr class). The guard rejects malformed Host values. It does not decide which
  hosts are trusted (see Out of scope).
- Measured with uvicorn 0.56, h11 0.16, httptools 0.9.0, starlette 1.10, Python 3.14, using a
  prototype guard implementing the rules in F2. "closed" means the server closed the socket after
  the response. "open" means it kept the connection alive.

## Language, framework, how it is run

Python ≥ 3.11, FastAPI, uvicorn, src layout, package `shortlinks_api` (unchanged).

- Install: `python -m pip install -e ".[dev]"`
- Lint/build: `python -m ruff check . && python -m compileall -q src`
- Test: `python -m pytest -q`
- Run: `python -m uvicorn shortlinks_api.main:app --http httptools --reload --port 8000`

## Features

### F1: Pin the HTTP parser to httptools
- Add `httptools>=0.6` and `starlette>=1.0.1` to `[project].dependencies`. Do **not** add
  `uvicorn[standard]`.
- Add a module constant `HTTP_PARSER: Final = "httptools"` in `src/shortlinks_api/main.py`. This
  is the parser we ship, and `test_wire.py` reads it to choose its "shipped" table.
- Update the run command to `--http httptools` in README.md (both places it appears) and in
  `.factory/project.json` → `commands.run`. Keep the substring `uvicorn shortlinks_api.main:app`
  (an existing acceptance test checks for it).

### F2: Host guard middleware (`src/shortlinks_api/hostguard.py`)
- `is_valid_host(value: bytes) -> bool`, a pure function implementing RFC 9112 §3.2 /
  RFC 3986 `uri-host [":" port]`:
  - The value must decode as ASCII. An **empty value is valid**.
  - Host part is either `[` … `]` whose inside parses with `ipaddress.IPv6Address`, or a
    reg-name/IPv4 made only of `A-Z a-z 0-9 - . _ ~ ! $ & ' ( ) * + , ; = %`. Anything else
    (`/ ? # @`, space, tab, control characters, `[`/`]` outside a valid literal, non-ASCII) is
    invalid.
  - Optional `:port` after the host part: 1 to 5 digits, value ≤ 65535. An empty port (`a:`) is
    invalid.
- `HostGuardMiddleware`, a **pure ASGI** class (`__init__(self, app)`,
  `async __call__(scope, receive, send)`), **not** `BaseHTTPMiddleware`:
  - Acts only when `scope["type"] == "http"` and `scope["http_version"] == "1.1"`. Lifespan,
    websocket, HTTP/1.0 and HTTP/2 pass straight through.
  - Collects every header named `host` (ASGI header names are lowercase bytes). Exactly one
    valid value means the app is called. Zero values, two or more, or one invalid value means it
    does **not** call the app and sends status 400 with headers
    `content-type: application/json` and `connection: close`, and body exactly
    `{"detail":"invalid or missing Host header"}`.
- Registered in `create_app()` with `app.add_middleware(HostGuardMiddleware)`, so it also wraps
  TestClient traffic. `Host: testserver` is valid, so no existing test changes.

### F3: `tests/test_wire.py`: raw-socket conformance table
- A fixture starts `uvicorn.Server(uvicorn.Config(create_app(db_path=<tmp_path>/wire.db),
  host="127.0.0.1", port=0, http=<parser>, log_level="critical", lifespan="on"))` in a daemon
  thread, waits for `server.started` (5 s limit), reads the bound port from
  `server.servers[0].sockets[0].getsockname()[1]`, and stops the server on teardown
  (`should_exit = True`, then join). **Never hardcode a port**: 8765 is held by the factory
  dashboard on this machine. Module-scoped per parser is fine.
- Parametrized over `parser in ("httptools", "h11")`. The expected table for `HTTP_PARSER` is the
  **shipped** table. The h11 table documents its known gaps, each with a comment naming the RFC
  rule it breaks.
- A helper `send_raw(port, data, timeout=2.0)` opens `socket.create_connection`, sends `data`,
  and reads responses: each status line plus headers, then the `Content-Length` body. It repeats
  while bytes keep arriving. It returns `(statuses: list[int], closed: bool)`, where `closed`
  means `recv` returned `b""` after the last response, before the timeout. It must not wait for
  a timeout on rows that close.
- The module docstring credits davidfowl/wirelab as **method only, no code or vectors copied**,
  and says why TestClient cannot replace these tests.
- Below, `BODY = b'{"url":"https://example.com/x"}'` and `CHUNKED_HEAD =`
  `b"POST /links HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"`.

| id | raw bytes sent | httptools (shipped) | h11 (documented) |
|---|---|---|---|
| bare_lf | `GET /health HTTP/1.1\nHost: a\n\n` | [400] closed | [200] open (gap: bare LF accepted, allowed by §2.2 but we prefer 400) |
| obs_fold | `GET /health HTTP/1.1\r\nHost: a\r\nX-A: b\r\n c\r\n\r\n` | [400] closed | [200] open (gap: §5.2) |
| two_cl | POST /links with `Content-Length: <len(BODY)>` and `Content-Length: 5`, then BODY | [400] closed | [400] closed |
| cl_te | POST /links, `Content-Length: 4` + `Transfer-Encoding: chunked`, body `2\r\n{}\r\n0\r\n\r\n`, then pipelined `GET /health HTTP/1.1\r\nHost: a\r\n\r\n` | [400] closed | [422, 200] open (gap: violates the §6.3 MUST close) |
| chunk_ext | `CHUNKED_HEAD + b"2;foo=bar\r\n{}\r\n0\r\n\r\n"` | [422] open (conformant: §7.1.1 ignore extension; `{}` fails validation) | [422] open |
| no_host | `GET /health HTTP/1.1\r\n\r\n` | [400] closed | [400] closed |
| space_colon | `GET /health HTTP/1.1\r\nHost : a\r\n\r\n` | [400] closed | [400] closed |
| two_host | `GET /health HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n` | [400] closed | [400] closed |
| abs_no_host | `GET http://a/health HTTP/1.1\r\n\r\n` | [400] closed | [400] closed |
| host_path | `Host: evil.example/abc?x=` on GET /health 1.1 | [400] closed | [400] closed |
| host_at | `Host: x@evil.example` | [400] closed | [400] closed |
| host_space | `Host: a b` | [400] closed | [400] closed |
| host_badv6 | `Host: [::1` | [400] closed | [400] closed |
| host_bigport | `Host: good:99999` | [400] closed | [400] closed |
| chunk_ext_ctl | `CHUNKED_HEAD + b"2;foo=\x01\r\n{}\r\n0\r\n\r\n"` | [400] closed | [422] open (gap: invalid grammar) |
| chunk_ext_empty | `CHUNKED_HEAD + b"2;\r\n{}\r\n0\r\n\r\n"` | [400] closed | [422] open (gap) |
| chunk_size_sp | `CHUNKED_HEAD + b"2 \r\n{}\r\n0\r\n\r\n"` | [400] closed | [422] open (gap) |
| http10_no_host | `GET /health HTTP/1.0\r\n\r\n` | [200] closed | [200] closed |
| empty_host | `GET /health HTTP/1.1\r\nHost:\r\n\r\n` | [200] open | [200] open |
| host_port_ok | `Host: localhost:8000` | [200] open | [200] open |
| host_v6_ok | `Host: [::1]:8000` | [200] open | [200] open |

(The `host_*` rows are `b"GET /health HTTP/1.1\r\nHost: <value>\r\n\r\n"`.) The first seven rows
are the job's list. The rest are research's extras, and the last four are allowed requests, so a
guard that rejects everything fails.

### F4: Docs and break-it record
- README gets a "Wire hardening" section: the parser is pinned to httptools and why, what the
  guard rejects, `python -m pytest -q tests/test_wire.py`, and a plain warning that
  **`SHORTLINKS_BASE_URL` must be set in any deployment reachable by untrusted clients**, because
  otherwise `short_url` reflects the client's Host header.
- TESTS.md gets a "Break-it check (wire)" section with the results of task 7.

## Acceptance criteria

Run everything from `projects/internal/shortlinks-api/` in the project `.venv`.

1. `python -m pip install -e ".[dev]"` exits 0, and afterwards `python -c "import httptools"`
   exits 0.
2. `pyproject.toml` `[project].dependencies` contains entries starting `httptools>=` and
   `starlette>=1.0.1`, and contains no `uvicorn[standard]`.
3. `python -m ruff check .` and `python -m compileall -q src` both exit 0.
4. `python -m pytest -q` exits 0 with more than 185 passed. No existing file under `tests/` is
   modified: `git diff --name-only -- tests/` prints nothing, because new test files are
   untracked until committed.
5. `python -c "from shortlinks_api.main import HTTP_PARSER; assert HTTP_PARSER == 'httptools'"`
   exits 0.
6. `README.md` contains `uvicorn shortlinks_api.main:app --http httptools` in both run-command
   places, and `.factory/project.json` `commands.run` contains `--http httptools`.
7. `python -m pytest -q tests/test_wire.py` exits 0 and finishes in under 30 s of wall time.
   Its collected test ids include every row id in the F3 table for both `httptools` and `h11`
   (check with `python -m pytest --collect-only -q tests/test_wire.py`).
8. For each F3 row, the httptools test asserts the exact `statuses` list **and** the `closed`
   flag in the table. Spot check: `no_host` → `([400], True)`, `chunk_ext` → `([422], False)`,
   `cl_te` → `([400], True)`, `empty_host` → `([200], False)`.
9. For each F3 row, the h11 test asserts the h11 column. `cl_te` under h11 is pinned as
   `([422, 200], False)`, with a comment citing RFC 9112 §6.3.
10. `test_wire.py` contains no hardcoded port number for the server (`port=0` only), and
    `grep -n "8765\|8000" tests/test_wire.py` shows no use in a server config.
11. `is_valid_host` unit tests (new module `tests/test_hostguard.py`) cover at least these, with
    the expected result:
    valid → `b""`, `b"a"`, `b"testserver"`, `b"localhost:8000"`, `b"10.0.0.1:0"`,
    `b"[::1]"`, `b"[::1]:65535"`, `b"go.internal"`, `b"a%20b"`;
    invalid → `b"a b"`, `b"a/b"`, `b"a?b"`, `b"a#b"`, `b"x@a"`, `b"[::1"`, `b"[zz]"`,
    `b"a:99999"`, `b"a:"`, `b"a:123456"`, `b"a\tb"`, `b"a\x01"`, `"é.example".encode()`.
12. Through TestClient, `GET /health` with `headers={"host": "evil.example/abc?x="}` returns 400
    with JSON body `{"detail":"invalid or missing Host header"}` and a `connection: close`
    header. With `headers={"host": "localhost:8000"}` it returns 200.
13. Calling the ASGI app from `create_app(db_path=…)` directly (hand-built scope, `asyncio`) with
    `http_version="1.1"` and **no** host header sends `http.response.start` status 400, and the
    route handler is not reached. The same scope with `http_version="1.0"` gets 200 on
    `/health`. A scope with `type="lifespan"` is passed through: the guard does not respond with
    `http.response.*` (test the middleware alone, wrapped around a stub app that records calls).
14. `HostGuardMiddleware` does not subclass `starlette.middleware.base.BaseHTTPMiddleware`
    (assert in a test).
15. Under the shipped parser, a valid `POST /links` with a correct `Content-Length` over a raw
    socket returns `[201]`, and the body's `short_url` starts with `http://a/` when
    `SHORTLINKS_BASE_URL` is unset and `Host: a` is sent. This proves the wire fixture serves real
    traffic, not just errors.
16. README contains a "Wire hardening" section with the sentence fragment
    `SHORTLINKS_BASE_URL must be set` and the command `python -m pytest -q tests/test_wire.py`.
17. TESTS.md contains a "Break-it check (wire)" section listing each mutation from task 7, and for
    each one the test id(s) that went red. Every mutation turned at least one test red.
18. The `test_wire.py` docstring mentions `davidfowl/wirelab` and the words `method only`.

## Task list for the builder

1. `pyproject.toml`: add `httptools>=0.6` and `starlette>=1.0.1` to dependencies, then reinstall.
   (AC 1, 2)
2. Write `src/shortlinks_api/hostguard.py` (`is_valid_host`, `HostGuardMiddleware`, fully
   type-annotated) and register it in `create_app()`. Add `HTTP_PARSER` to `main.py`. (F1, F2)
3. Write `tests/test_hostguard.py`: AC 11 to 14.
4. Write `tests/test_wire.py`: server fixture, `send_raw`, both tables and the AC 15 happy path.
   Keep the vectors as `bytes` literals in a dict keyed by row id. (AC 7 to 10, 15, 18)
5. Update the README run commands and the "Wire hardening" section, plus `.factory/project.json`
   `commands.run`. (AC 6, 16)
6. Run lint, compileall and the full test suite. Time `tests/test_wire.py`. (AC 3, 4, 7)
7. Break-it check (skill `break-it-check`), one change at a time, reverted after each:
   (a) remove the `add_middleware` line; (b) set `HTTP_PARSER = "h11"`; (c) change the
   duplicate-Host check to allow 2; (d) make `is_valid_host` return True for `/`; (e) delete the
   `http_version == "1.1"` condition (HTTP/1.0 without Host must then fail a test). Record the
   red test ids in TESTS.md. (AC 17)

## Out of scope

- An allow-list of trusted hosts (`SHORTLINKS_ALLOWED_HOSTS` / `TrustedHostMiddleware`). It is a
  separate idea, and README's `SHORTLINKS_BASE_URL` warning covers it for now.
- Making h11 strict. Its gaps happen inside the parser, where no ASGI middleware can reach. We
  document them and ship httptools.
- Changing how a chunk extension is handled (422 is conformant).
- CI workflow changes or a parser matrix in CI. The existing path-filtered workflow runs
  `pytest`, which already covers both parsers.
- HTTP/2, TLS, proxies, request-smuggling fuzzing (HTTP Garden etc.), rate limiting, auth.
- Copying any code or test vectors from wirelab.
