PASS

# REVIEW: factory-status-light, release 2 (`blocked=1`)

Sentinel, 2026-12-19. Checked against SPEC.md (release 2) criteria 1-27. This replaces the release-1
re-check of 2026-12-18. It builds and passes the PC tests. No board was attached, so B8-B10 (magenta on a
real LED) are still open in the README.

## Gates re-run for this review

| Check | Result |
|-------|--------|
| `pio run` (`GIT_CEILING_DIRECTORIES=C:/Users/choat`) | `[SUCCESS]`, no `warning:` lines |
| CTest (fresh `host/build`) | 2/2 pass (`core`, `acceptance`) |
| `python -m pytest tools -q` | 430 passed |
| repo root: `python -m unittest discover -s tests -p test_web.py` | 12 passed |
| `grep -rE "esp_\|freertos\|driver/" core/` | no output (exit 1) |

## What I checked beyond TESTS.md

- **Firmware (`core/src/status.c`).** `blocked` is a known key and goes through the same `val_len == 1`
  and `0`/`1` check as the other keys, so `blocked=2`, `blocked=` and `blocked=10` are rejected. The
  default is 0. `APP_MODE_BLOCKED` comes after DAEMON_DOWN and before FAILED in both the enum and
  `app_status_mode`. The blink uses `now_ms % 4000 < 2000`, which is correct across the uint32 wrap
  because 4000 is used directly and not derived from a difference. `app_mode_name` has the new case.
  `main.c` only changes a log string.
- **Endpoint (`factory/web/app.py:100-113`).**
  - `github_auth` copies only `ok` and `checked`, so `detail` can't leak, and it treats a non-dict kv
    value as missing.
  - `unshipped_count` uses `MAX(id)` per non-null branch across **all** builds, so a newer build of any
    status supersedes an older one, as the SPEC requires. It reads the same `list_builds(limit=20,
    status="unshipped")` window that `daemon.check_github` reships from (`factory/daemon.py:219`).
    `list_builds` orders by `id DESC`, so the window is the newest 20.
- **Where the kv value comes from.** `github.auth_status` returns `"ok": bool(ok)` (`factory/github.py:37`),
  so the bridge's `is False` test matches what the daemon actually writes.
- **README "skipped in config" claim.** `pipeline.reship` treats `out.get("skipped")` as a problem and sets
  `unshipped` (`factory/pipeline.py:634-636`). The README is correct that such a build keeps the light
  magenta.
- **Other readers of `github:auth`.** The dashboard banner (`app.py:172`) still reads the raw kv value.
  It is unaffected because the new fields are only added to `/api/status`.
- **Fixture vs. endpoint.** The fixture's top-level keys and `github` keys match the endpoint's.
  `test_web.py` locks this (criterion 23).
- **The diff** keeps every release-1 exact-line assertion, widened to 5 fields. `.factory/project.json`
  is unchanged.

No problems that fail the review.

## Later

- `factory/daemon.py:217-219` only reships automatically when the login goes from bad to good. A build
  that is `unshipped` for another reason while the login is fine keeps the light magenta until someone
  ships it from its build page. The README's "Clearing magenta" step 2 covers this ("or ship them straight
  away"), but it could say so outright.
- The same reship loop also retries superseded unshipped rows (such as #14 on the live DB), which the
  light no longer counts. This is harmless, but it opens a PR for an outdated build. It belongs to the
  daemon, not this project.
- An unshipped build drops out of the count once 20 newer unshipped rows exist. This is by SPEC (it is the
  daemon's window), so magenta can clear without anyone acting in a very busy factory.
- Line endings: several changed files are CRLF in the working copy (`app.py`, `status.c`, `status.h`,
  `test_acceptance.c`, `GATES.md`), and git will normalise them to LF. Check that the commit diff isn't a
  whole-file rewrite.
- Still needs a board: B8 (`ok BLOCKED` plus a slow magenta blink), B9 (telling magenta from red at a
  glance), and B10 (end to end with an invalid token, after merging).
