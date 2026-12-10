# FIXES: shortlinks-api (Patch, 2026-12-09)

Round 1, in response to REVIEW.md. No existing tests were changed or removed.
`ruff check .`: clean. `pytest -q`: 80 passed (68 existing + 12 new regression tests in `tests/test_api.py`).

## 1. Blocking: a huge `offset` on `GET /links` caused a 500 (OverflowError in sqlite3)
- Root cause: `offset` was `Query(ge=0)` with no upper bound, so values above SQLite's signed
  64-bit INTEGER range reached the driver.
- Fix: `src/shortlinks_api/main.py` now uses `Query(ge=0, le=MAX_OFFSET)` with
  `MAX_OFFSET = 2**63 - 1`, so out-of-range values are rejected with 422 before they reach the database.
- Tests: `test_huge_offset_is_422_not_500` (both repro URLs from the review give 422),
  `test_max_sqlite_offset_is_accepted` (the boundary value gives 200 and `[]`).

## 2. Stored URL could differ from `Location`; IDN hosts were percent-encoded into dead links
- Root cause: `_check_url` validated with `AnyHttpUrl` but stored the raw string. Starlette's
  `RedirectResponse` then applied `quote()` to it, which percent-encoded non-ASCII hosts and
  control characters, so the redirect target no longer matched the stored URL.
- Fix (`src/shortlinks_api/models.py`, new `normalize_url`):
  - URLs containing C0/C1 control characters or DEL (`\r`, `\n`, `\t`, `\x00`, `\x7f`, ...) are rejected with 422.
  - Non-ASCII hosts are converted to punycode (the host comes from pydantic's IDNA
    normalization; userinfo and port are kept).
  - The URL is then quoted with the same safe-character set that `RedirectResponse` uses. The
    stored URL is therefore exactly what goes into `Location`, and Starlette's second quote
    leaves it unchanged because `%` is in the safe set.
  - URLs that are already ASCII and safe are stored byte-for-byte unchanged. All AC 3/5/9 tests
    still pass with exact equality. The 2048-character limit is checked again after encoding.
- Tests:
  - `test_control_characters_rejected` (4 cases)
  - `test_idn_url_stored_as_punycode_and_matches_location`
  - `test_idn_url_keeps_port_and_userinfo`
  - `test_url_with_space_matches_location`
  - `test_ascii_url_stored_unchanged`

## 3. Minor: every route returned 500 when the lifespan had not run
- Root cause: `get_repo` read `app.state.repo`, which only the lifespan sets.
- Fix: `get_repo` creates the `LinkRepository` lazily, guarded by a lock, when it is missing.
  On shutdown the lifespan sets `app.state.repo = None` after closing it, so a closed
  connection is never reused.
- Test: `test_works_without_lifespan` (`TestClient` without `with`: health, create, redirect, stats).

# Round 2 (Patch, 2026-12-09), in response to REVIEW.md round 2

No existing tests were changed or removed. `ruff check .`: clean. `pytest -q`: 121 passed
(109 existing + 12 new regression tests at the end of `tests/test_api.py`). Every repro from the
review was confirmed first (500, 201 x4, 405), then checked again after the fix, both in
TestClient and on a live uvicorn server.

## 1. Blocking: a lone UTF-16 surrogate in the JSON body caused a 500 instead of a 422
- Root cause: Pydantic correctly rejected the value, but FastAPI's default
  `RequestValidationError` handler echoes `input` back, and `JSONResponse.render` encodes as
  UTF-8, which raises on lone surrogates.
- Fix (`src/shortlinks_api/main.py`): added `AsciiJSONResponse` (`json.dumps(..., ensure_ascii=True)`)
  and `validation_error_handler`, registered in `create_app` for `RequestValidationError`. The
  body is the same `{"detail": jsonable_encoder(exc.errors())}` as the default handler, so the
  422 format is unchanged. Surrogates are now written as `\ud800` escapes.
- Tests: `test_lone_surrogate_in_body_is_422_not_500` (surrogate in `url`, in `code`, and a low
  surrogate), `test_validation_error_shape_unchanged`.

## 2. URLs that only validate through WHATWG repair were stored unrepaired
- Root cause: `normalize_url` validated with `AnyHttpUrl`, which treats a backslash as `/` and
  repairs `https:host`, but stored the raw string. The stored URL could point to a different
  host (`https://example.com\@evil.com/` goes to `evil.com`) or could not be followed at all.
- Fix (`src/shortlinks_api/models.py`, `normalize_url`): reject with 422 any URL that contains
  `\` or whose `urlsplit(...).netloc` is empty. I rejected rather than storing `str(parsed)`
  because that would add a trailing `/` and break the exact-URL checks for AC 3/5/9.
- Tests: `test_urls_needing_whatwg_repair_are_rejected` (the 3 review inputs plus a backslash in
  the path, `https:/example.com` and `http:///example.com`).

## 3. Minor: `HEAD /{code}` returned 405
- Fix (`src/shortlinks_api/main.py`): added a separate `@app.head("/{code}")` handler that returns
  the same 302 and `Location` but uses `repo.get`, so it does **not** count a click (probes from
  link checkers are not visits). Unknown codes return 404. The handler is separate from GET,
  not `api_route(methods=[GET, HEAD])`, which gave a duplicate OpenAPI operation ID warning.
- Tests: `test_head_redirects_without_counting_click`, `test_head_unknown_code_is_404`.

## Round 3 (Patch, 2026-12-09), fixing REVIEW.md round 3

1. **Blocking: `NaN` / `Infinity` / `-Infinity` / `1e999` in the body gave 500 instead of 422.**
   - Reproduced: all four review bodies returned 500.
   - Cause: Python's JSON parser accepts these tokens (and turns `1e999` into `inf`). The validation error echoes the value as `input`, and `AsciiJSONResponse` renders with `allow_nan=False`, which raised `ValueError`.
   - Fix (`main.py`): new `finite_json()` walks the encoded error list and replaces any non-finite float with its string (`"nan"`, `"inf"`, `"-inf"`). `validation_error_handler` uses it. `allow_nan=False` stays, so responses are always strict JSON.
   - Tests: `tests/test_fixes_round3.py::test_non_finite_numbers_in_body_give_422` covers the four review bodies plus one nested case, and parses the response with a strict parser that fails on `NaN`/`Infinity` tokens.
2. **Minor: `HEAD /health` and `HEAD /links` returned 404 because of the `HEAD /{code}` catch-all.**
   - Fix (`main.py`):
     - `HEAD /health` now has its own handler (declared before the catch-all) and returns 200. I used a separate `@app.head` instead of `api_route(methods=["GET","HEAD"])` to avoid FastAPI's duplicate operation-ID warning.
     - `head_link` returns 405 for reserved codes, with an `Allow` header built from the routes registered on that path. `HEAD /links` gives `405`, `Allow: GET, POST`.
   - Tests: `test_head_health_is_200`, `test_head_links_is_405_with_allow`, and `test_head_on_a_link_still_redirects_without_counting` (checks that HEAD on a link still redirects, a HEAD doesn't count a click, and an unknown code is still 404).

Checks: `ruff check .` passes. `pytest -q`: 157 passed (149 before, plus 8 new). No test was weakened or changed.
