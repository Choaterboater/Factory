PASS

# TESTS: shortlinks-api (QA: Sentinel, 2026-12-09, round 4 after FIXES.md round 3)

I wrote these tests from SPEC.md and REVIEW.md, using my own inputs. I did not change any app code.
- `tests/test_acceptance.py`: 38 tests covering acceptance criteria 1-18.
- `tests/test_qa_regressions.py`: 29 tests for the round-1 findings.
- `tests/test_qa_round3.py`: 28 tests for the round-2 findings.
- `tests/test_qa_round4.py` (new): 28 tests for the round-3 fixes. They cover non-finite numbers, HEAD and other methods.

## Build and test run

- `python -m pip install -e ".[dev]"`: exit 0
- `python -m ruff check . && python -m compileall -q src`: `All checks passed!`, exit 0
- `python -m pytest -q`: **185 passed**, exit 0. The one warning is a Starlette httpx deprecation and does no harm.
- Live smoke test: uvicorn on a port the OS picked, with a temp `SHORTLINKS_DB_PATH` and `SHORTLINKS_BASE_URL=https://go.internal/`.
  - `/health`: 200, `{"status":"ok","version":"0.1.0"}`. `HEAD /health`: 200.
  - Body `{"url": NaN}`: 422. Body `{"url": 1e999}`: 422.
  - Create `live-4`: 201, and `short_url` is `https://go.internal/live-4`.
  - `HEAD /live-4`: 302. `HEAD /links`: 405 with `Allow: GET, POST`.
  - `GET /live-4`: 302, with `location: https://example.com/live`. Stats then show `clicks: 1`.
  - DELETE: 204. GET afterwards: 404.
  - The server log has 0 tracebacks and 0 responses with status 500.
- No `*.db` files exist outside `.venv`.

## Acceptance criteria

| AC | Criterion | Result | Test(s) |
|----|-----------|--------|---------|
| 1 | install, ruff, pytest exit 0 | PASS | gate run above; `test_ac01_lint_and_compile` |
| 2 | `/health` 200 `{"status":"ok","version":"0.1.0"}` | PASS | `test_ac02_health` |
| 3 | POST random code: 201, exact Link keys, `^[A-Za-z0-9]{7}$`, clicks 0, last_clicked_at null | PASS | `test_ac03_create_random` |
| 4 | `short_url` = base/code: env base with or without a trailing `/`, or the request base | PASS | `test_ac04_short_url` (4 cases), live smoke |
| 5 | custom code `docs-home` gives 201 | PASS | `test_ac05_custom_code` |
| 6 | duplicate custom code gives 409 | PASS | `test_ac06_duplicate_code_409` |
| 7 | every invalid input in the spec gives 422. Boundary values (2048-char URL, 3- and 32-char codes) are accepted | PASS | `test_ac07_validation_422` (15), `test_ac07_boundaries_accepted`, `test_non_finite_bodies_give_strict_422` (8) |
| 8 | 50 generated codes are distinct | PASS | `test_ac08_fifty_distinct` |
| 9 | `GET /{code}` gives 302 with `Location` equal to the stored URL | PASS | `test_ac09_redirect_302` and the URL regression tests |
| 10 | 3 clicks give `clicks == 3` and set `last_clicked_at`. Another link stays at 0 | PASS | `test_ac10_click_counting`, `test_head_does_not_count_but_get_does` |
| 11 | `GET /links/{code}` does not count a click | PASS | `test_ac11_inspect_does_not_count` |
| 12 | `/nope123` and `/links/nope123` give 404 JSON with `detail` | PASS | `test_ac12_unknown_404` |
| 13 | list is newest first. `limit=1&offset=1` works. `limit` 0 and 101 give 422 | PASS | `test_ac13_*`, the pagination regression tests |
| 14 | DELETE gives 204, then 404 on redirect, get and a second delete | PASS | `test_ac14_delete` |
| 15 | data persists across a new app instance | PASS | `test_ac15_persistence`, `test_restart_after_lifespan_shutdown` |
| 16 | 20 concurrent redirects give `clicks == 20` | PASS | `test_ac16_*` |
| 17 | `/items` 404, `/docs` 200, all 6 operations in OpenAPI | PASS | `test_ac17_routes_and_docs` |
| 18 | `*.db` in `.gitignore`, no `.db` files, README documents run, env vars and curl examples | PASS | `test_ac18_gitignore_and_readme`, `find` |

## REVIEW.md round-3 findings, re-checked

1. **Blocking: `NaN`/`Infinity`/`1e999` in the body gave a 500. Fixed.**
   - Every one of these returns 422 with strictly valid JSON (no `NaN`/`Infinity` tokens), and nothing is stored:
     - the four bodies from the review
     - bare `NaN`, `Infinity` and `1e999` bodies, and `[NaN, -Infinity]`
     - `code: NaN`
     - nested non-finite values in a list or object
     - `-1e999`
     - a URL that is too long combined with `code: 1e999`
   - Finite values (`1e308`, `-0.0`, `12345`) are still echoed as numbers, so the fix does not change normal error output.
   - A 5000-digit integer gives 400 ("error parsing the body"), not 500.
   - `NaN` in an ignored extra field still creates the link (201).
2. **Minor: HEAD on fixed routes gave 404. Fixed.**
   - `HEAD /health`, `/docs`, `/redoc`, `/openapi.json`: 200.
   - `HEAD /links`: 405 with `Allow: GET, POST`.
   - `HEAD /Links` and `HEAD /HEALTH` are treated as ordinary codes (404). Those codes cannot be created, because reserved codes are checked case-insensitively.
   - HEAD on a link: 302 and no click counted.
   - PUT, PATCH and OPTIONS on `/health`, `/links` and `/abc1234` still give 405.

## Notes (non-blocking)

- The `Allow` header on Starlette's own 405 responses lists only the first matching route. For example, `PUT /links` returns `Allow: POST`, though GET is allowed too. This is framework default behaviour and the spec doesn't cover it.
- **SPEC Task 6, "CI green on PR": pending, not verified.** `gh auth status` still reports a failed login for github.com. The project files are untracked, and no PR exists. To finish:
  1. Run `gh auth login`.
  2. Commit, push and open the PR.
  3. Check the CI run, then merge.
