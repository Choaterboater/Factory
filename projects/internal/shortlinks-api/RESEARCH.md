# RESEARCH: raw-socket HTTP conformance tests + missing-Host guard

Date: 2026-12-27 · Author: Scout · Job: pin uvicorn's handling of malformed requests in
`tests/test_wire.py` and add a Host guard middleware.

## Evidence base (read this first)

`research/` is **empty**: every source returned 0 items or failed (Reddit 403, Bluesky 403,
X/Firecrawl skipped, HN/GitHub/StackOverflow 0). The topic line was the generic
"raw socket http conformance tests plus", the same query-wording problem as the last seven runs.
So this report rests on:

1. **Our own measurements**: the real app run under uvicorn on a free port and hit with raw
   sockets, once per parser (`--http h11`, `--http httptools`, `--http auto`). Versions: project
   venv uvicorn 0.56 / h11 0.16 / starlette 1.10; scratch venv uvicorn 0.58 / httptools 0.9 /
   h11 0.16 / starlette 1.11.2 / Python 3.14. The two venvs gave the same results.
2. **Targeted web searches** (cited inline).

## The finding that changes the job: which parser are we testing?

`pyproject.toml` depends on plain `uvicorn`, **not** `uvicorn[standard]`, so **`httptools` is not
installed** in the project venv or in CI (ubuntu, `pip install -e .[dev]`). uvicorn's default
`--http auto` uses httptools only when it is installed and falls back to **h11** otherwise. The
job's numbers (5 of 7 rejected, Host missing let through) match **httptools**. What we actually
ship today is **h11**, and h11 behaves almost the opposite way:

| # | Raw request (job's 7 + extras) | httptools | h11 (what we ship) | RFC 9112 says |
|---|---|---|---|---|
| 1 | bare LF line endings | 400 | **200** | MAY accept a bare LF (§2.2), so 400 is our choice of strictness |
| 2 | obs-fold (folded header) | 400 | **200** | MUST either reject with 400 or unfold to SP (§5.2) |
| 3 | two different Content-Lengths | 400 | 400 | treat as an unrecoverable error, 400 (§6.3) |
| 4 | Content-Length + Transfer-Encoding | 400 + `connection: close` | **422, connection left open, pipelined 2nd request served** | MAY process by TE, but **MUST close the connection** (§6.3) → **h11 path violates a MUST** |
| 5 | valid chunk ext `2;foo=bar` | 422 | 422 | MUST ignore unrecognized extensions (§7.1.1) → **422 is conformant; not a bug** |
| 6 | HTTP/1.1, no Host | **200** (job saw 404 on `/`) | 400 | MUST 400 (§3.2) |
| 7 | space before colon `Host : x` | 400 | 400 | MUST 400 (§5.1) |
| 8 | two Host lines | **200** | 400 | MUST 400 (§3.2) |
| 9 | HTTP/1.0, no Host | 200 | 200 | allowed; Host is required for 1.1 only |
| 10 | `Host:` empty value | 200 | 200 | valid only when the target has no authority; leave it alone |
| 11 | absolute-form target, no Host | **200** | 400 | MUST 400 (§3.2: "any HTTP/1.1 request") |
| 12 | chunk ext with bare LF | 400 | 400 | |
| 13 | chunk ext with a control char `;foo=\x01` | 400 | **422** | invalid grammar, should be 400 |
| 14 | empty chunk ext `2;` | 400 | **422** | invalid grammar, should be 400 |
| 15 | chunk size with trailing space `2 ` | 400 | **422** | invalid grammar, should be 400 |
| 16 | chunk data with no CRLF after it (CVE-2025-43859 shape) | 400 | 400 | h11 ≥ 0.16 fixed it |
| 17 | `0x2` chunk size | 400 | 400 | |
| 18 | `Transfer-Encoding: gzip` only | 400 | 400 | |

Conclusions:

- **A pure-ASGI middleware can fix only the Host rows (6, 8, 11).** Rows 1, 2, 4 and 13 to 15
  happen inside the parser, and the app never sees the bytes. Under h11 no middleware can make
  bare LF or folding return 400, and none can force the close after CL+TE.
- So the test cannot "pin all 7 status codes" without first **picking a parser**. Pinning against
  whichever parser happens to be installed would pass on a dev box that has httptools and fail in
  CI (or the reverse).
- The two parsers fail in **complementary** ways: httptools is strict on framing but ignores Host,
  and h11 enforces Host but is lax on framing. httptools plus a Host middleware covers all 18 rows.

## Who wants this and why

- **Us (internal, Sentinel/Bolt)**: the `wire-refuse-list` skill says every HTTP service we ship
  gets this check. shortlinks-api is the first to get it, so this test becomes the template.
- **Anyone running FastAPI behind a proxy.** Request smuggling needs a front proxy and a back
  server that frame the same bytes differently. h11's CVE-2025-43859 was exactly that: "exploitation
  requires the combination of buggy h11 with a buggy (reverse) proxy"
  ([NVD](https://nvd.nist.gov/vuln/detail/CVE-2025-43859), [Snyk](https://security.snyk.io/vuln/SNYK-PYTHON-H11-10293728)).
  Our row 4 result (h11 keeps the connection open after CL+TE and serves the next request) is the
  same class of problem.
- **Anyone who derives URLs from Host**, which includes this app: see the next section.

## Pain points (with sources)

1. **Host is trusted and reflected.** X41-2026-002 / GHSA-86qp-5c8j-p5mr: Starlette did not
   validate Host and rebuilt `request.url` from it, so `Host: foo?` bypassed path-based auth, and
   X41 found auth bypass, SSRF and RCE in real projects. The PoC worked under **uvicorn**, daphne,
   hypercorn and granian, so none of these servers rejects a bad Host. Affected `starlette >=0.8.3,<1.0.1`, fixed in 1.0.1
   ([X41 advisory](https://www.x41-dsec.de/lab/advisories/x41-2026-002-starlette),
   [GHSA](https://github.com/Kludex/starlette/security/advisories/GHSA-86qp-5c8j-p5mr)).
   **In our app**, `short_url_for()` uses `request.base_url` when `SHORTLINKS_BASE_URL` is unset.
   Measured on starlette 1.11.2: `Host: evil.example` → `short_url=http://evil.example/<code>`
   (reflected). Malformed values (`evil.example/abc?x=`, `a b`, `x@evil.example`, `[::1`,
   `good:99999`) fall back to the server address and still get a 201, where RFC 9112 §3.2 says
   "invalid field value" → 400. Also, our `fastapi>=0.115` floor does not stop a resolver from
   picking a starlette older than 1.0.1.
2. **Missing Host ignored by httptools** (row 6 above). I found no uvicorn issue that tracks it, and
   uvicorn's httptools path only sends 400 when the parser raises
   ([httptools_impl.py](https://sources.debian.org/src/python-uvicorn/0.38.0-1/uvicorn/protocols/http/httptools_impl.py)).
   The RFC rule applies to HTTP/1.1 only
   ([MDN Host](https://developer.mozilla.org/docs/Web/HTTP/Headers/Host)).
3. **Parser behaviour silently depends on what's installed** (`--http auto`). This comes from our
   measurement, not from a source. Nobody notices until someone adds `uvicorn[standard]` or removes it.
4. **Upgrades can loosen parsing without notice.** h11 accepted malformed chunk terminators until
   0.16 (CVE above). That is the reason for a regression test, as the job says.

## Existing tools people use or compare

| Tool | What it does | Weakness for us |
|---|---|---|
| [HTTP Garden](https://github.com/narfindustries/http-garden) ([paper](https://arxiv.org/abs/2405.17737)) | Differential fuzzer across many HTTP/1.1 servers and proxies, uvicorn among them; reports 100+ bugs found | Docker-heavy research rig. Fuzzes the server, not our app with our middleware. Not a CI unit test |
| [davidfowl/wirelab](https://github.com/davidfowl/wirelab) (173★, pushed today, **no licence**) | Source of the "send fixed malformed bytes, pin the response" method, plus "break it on purpose" | No licence → **idea only, copy no code or test vectors verbatim**. Write our own byte strings (the table above is ours) |
| Http11Probe (mda2av.github.io/Http11Probe) | Per-case Host-header docs (missing, empty, HTTP/1.0) showed up in search | Its pages returned 404 when fetched today, so it is unverified; don't rely on it |
| PortSwigger smuggling guidance / T-Reqs / Gudifu ([PortSwigger](https://portswigger.net/web-security/request-smuggling/finding)) | Manual and grammar-based smuggling probes against proxy+server pairs | Pentest tools, not regression tests |
| `TestClient` / httpx (what our 7 test modules use) | In-process ASGI calls | **Bypasses the HTTP parser entirely** and always sets `Host: testserver`. It cannot see any row in the table, which is why the job needs a real socket |

Nothing off the shelf gives a small pytest file that runs our app under a real server and pins
the statuses. Building it is the right call.

## Recommendations: what we must build

1. **Pick the parser explicitly. Recommended: httptools.** Add `httptools>=0.6` to
   `[project].dependencies` (it installed from a wheel on Windows / Py3.14 here; Linux wheels exist)
   and change the documented run command to `--http httptools`. Don't add `uvicorn[standard]`,
   which also pulls in uvloop, watchfiles and websockets. With httptools plus the Host middleware all 18 rows
   give a 400, or a conformant 422 for row 5. If the plan rejects a new dependency, the fallback is h11 plus the middleware,
   and then rows 1, 2, 4 and 13 to 15 must be **documented as accepted** in the test table, not hidden.
2. **`tests/test_wire.py`, parametrized by parser.** Start
   `uvicorn.Server(Config(app, host="127.0.0.1", port=0, http=<parser>))` in a thread (or a
   subprocess), read the real bound port, and wait for `server.started`. **Never hardcode a port**:
   8765 on this machine is held by the factory dashboard (`factory serve`), and my first probe
   silently measured that server instead of ours. Keep one expected-status table per parser
   (the table above). Skip the httptools half with `pytest.importorskip("httptools")` only if
   recommendation 1 is rejected. Use a `tmp_path` DB. Use `socket.create_connection(timeout=…)`,
   read until the headers end, and pin the **status line**. For CL+TE also pin
   **connection closed after the response** (send a pipelined second request and assert it gets
   no response). This is the row that currently breaks a MUST under h11.
3. **Host guard as a pure ASGI middleware** (not `BaseHTTPMiddleware`), added in `create_app()`
   so TestClient-based tests also cover it. Rules, all from RFC 9112 §3.2:
   - only for `scope["type"] == "http"` and `scope["http_version"] == "1.1"`. Lifespan, HTTP/1.0 and
     HTTP/2 pass through.
   - 400 if there are **zero** Host headers, **more than one**, or the value isn't
     `uri-host [":" port]` (reject `/ ? # @`, whitespace, control characters, a bad bracketed IPv6, a port
     that isn't 1 to 5 digits or is >65535). **Allow an empty value** (rows 9 and 10 stay 200, and both
     parsers accept it).
   - Return a short plain or JSON 400 body with `connection: close`, and don't call the app.
   Unit-test it through TestClient with `headers={"host": …}` overrides. To test a missing Host
   in-process, call the ASGI app directly with a hand-built scope, because TestClient always adds Host.
4. **Stop reflecting the Host header into `short_url` unless asked to.** Minimum: in README, say plainly that
   `SHORTLINKS_BASE_URL` must be set in any deployment reachable by untrusted clients. Better
   (a plan decision, small): an optional `SHORTLINKS_ALLOWED_HOSTS` list checked by the same
   middleware, or Starlette's `TrustedHostMiddleware`, returning 400 for others. Also add a
   `starlette>=1.0.1` floor (GHSA-86qp-5c8j-p5mr).
5. **Break-it check before calling it done** (skill `break-it-check`): remove the middleware, swap
   `--http httptools` for `h11`, and change the duplicate-Host check to `> 2`. Each change must turn at
   least one test red. Record the results in TESTS.md.

## Notes for the plan/build steps

- CI (`.github/workflows/internal-shortlinks-api.yml`) runs ubuntu / Py 3.12 and already
  path-filters on this folder, so no CI change is needed unless a parser matrix is wanted.
- Expect `"Invalid HTTP request received."` warnings in the server log for parser rejections.
  Run the server with `log_level="warning"` or capture the log so the test output stays clean.
- Keep all existing tests (7 modules). The middleware must not change any TestClient result,
  because TestClient always sends `Host: testserver`, which is valid.
- wirelab has no licence: write our own vectors, and credit it as "method only" in the test
  module docstring.

Sources: [NVD CVE-2025-43859](https://nvd.nist.gov/vuln/detail/CVE-2025-43859) ·
[Snyk h11](https://security.snyk.io/vuln/SNYK-PYTHON-H11-10293728) ·
[X41-2026-002](https://www.x41-dsec.de/lab/advisories/x41-2026-002-starlette) ·
[GHSA-86qp-5c8j-p5mr](https://github.com/Kludex/starlette/security/advisories/GHSA-86qp-5c8j-p5mr) ·
[HTTP Garden](https://github.com/narfindustries/http-garden) · [paper](https://arxiv.org/abs/2405.17737) ·
[uvicorn httptools_impl.py](https://sources.debian.org/src/python-uvicorn/0.38.0-1/uvicorn/protocols/http/httptools_impl.py) ·
[MDN Host](https://developer.mozilla.org/docs/Web/HTTP/Headers/Host) ·
[PortSwigger](https://portswigger.net/web-security/request-smuggling/finding) ·
[wirelab](https://github.com/davidfowl/wirelab)
