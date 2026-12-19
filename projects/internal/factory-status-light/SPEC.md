# SPEC: factory-status-light, release 2: the "needs you" colour (`blocked=1`)

Atlas, 2026-12-19. This adds to the first release (its SPEC is `git show 4856383:projects/internal/factory-status-light/SPEC.md`).
Everything in that release stays: the protocol rules, the 30 s stale timer, the colours, the serial link
and all of its tests. Based on `RESEARCH.md` (Scout, 2026-12-19); its recommendations are cited as **[R1]**
to **[R6]**.

## What it does and who it is for

The light covers "working" (blue), "idle" (green) and "broken" (red). It has no state for "finished,
but waiting on **you**". On 2026-12-19 Herald's GitHub token went invalid. Every finished build became
`unshipped`, and the light stayed green or blue for hours while `gh auth login` would have fixed all of
them. This release adds a **slow magenta blink** that means "act now". It is ranked just below "daemon
stopped". It turns on when the stored GitHub login check (kv `github:auth`) says it failed, or when a
branch's newest build is `unshipped`. Getting this to fire takes three pieces: the dashboard's
`/api/status` has to report the two facts (it doesn't today, which is why `failed=1` has never fired
[R1]), the bridge turns them into `blocked=<0|1>`, and the firmware shows it. It is for the factory
operator (the user).

## Language, framework, how it runs (unchanged except where noted)

- **Firmware:** C99, PlatformIO + ESP-IDF, `esp32-s3-devkitc-1`. Logic in `core/`, hardware in `src/`.
  `pio run`, with `$env:GIT_CEILING_DIRECTORIES="C:/Users/choat"` set first in PowerShell on this PC.
- **Core tests:** CMake + CTest in `host/` (`core` and `acceptance` programs).
- **Bridge:** Python 3.10+, `tools/status_bridge.py`, tests `python -m pytest tools -q`.
- **New: the dashboard endpoint.** `factory/web/app.py` (FastAPI) at the **repository root**, outside
  this project folder. It gets one small additive change and a test in `tests/test_web.py`. Run that test
  from the repo root (`D:\factory\worktrees\internal-factory-status-light`) with
  `python -m unittest discover -s tests -p test_web.py`. This is deliberate [R1]: a bridge change on its
  own would pass every test and never light up.

## The line protocol: what changes

```
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1>\n
```

- `blocked` becomes the fifth **known** key. The rules for known keys apply: the value must be exactly
  `0` or `1`, or the whole line is rejected. A missing `blocked` defaults to `0`.
- The bridge **always** sends all five fields, in the order shown. The longest line,
  `S running=1 paused=1 failed=1 daemon=1 blocked=1`, is 48 characters, under the 64 limit.
- Mixing versions is safe either way: old firmware ignores `blocked` as an unknown key, and new firmware
  given an old bridge's 4-field line treats it as `blocked=0`.

## Priority order (new row 3; checked top to bottom, the first match wins)

| # | Condition | LED (R,G,B) | Mode name |
|---|-----------|-------------|-----------|
| 1 | No valid line yet, or `t - last_valid >= 30000` | dim white `(12,12,12)` solid | `STALE` |
| 2 | `daemon=0` | red `(150,0,0)` when `t % 2000 < 1000`, otherwise off | `DAEMON_DOWN` |
| **3** | **`blocked=1`** | **magenta `(120,0,120)` when `t % 4000 < 2000`, otherwise off `(0,0,0)`** | **`BLOCKED`** |
| 4 | `failed=1` | red `(150,0,0)` solid | `FAILED` |
| 5 | `paused=1` | amber `(120,50,0)` solid | `PAUSED` |
| 6 | `running=1` | blue `(0,0,255)` scaled by `pulse(t)` | `RUNNING` |
| 7 | otherwise | green `(0,60,0)` solid | `IDLE` |

The blocked blink runs at half the daemon-down rate (2 s on, 2 s off), so the two can be told apart by
timing as well as by colour [R4]. New constants in `core/include/status.h`: `APP_BLOCKED_PERIOD_MS 4000u`
and `APP_COLOUR_MAGENTA ((app_rgb_t){120, 0, 120})`. While blocked, the light hides the blue "running"
pulse. That is intended: you need to act first [R5].

## The endpoint: two new fields in `/api/status` [R1]

Added to the dict that `api_status()` returns in `factory/web/app.py`. The existing keys stay as they are.

```json
"github": {"ok": false, "checked": "2026-12-19T14:30:56+00:00"},
"unshipped": 8
```

- `github`: always present. `ok` and `checked` are copied from kv `github:auth`. When the key is missing,
  or a field is missing from it, that field is `null`. `ok` is never derived from `detail`, and `detail`
  is not included in the response.
- `unshipped`: an integer ≥ 0. Rule: take `state.list_builds(conn, limit=20, status="unshipped")` (the same
  window the daemon reships from). Count a row only when **no build with a higher `id` has the same
  non-null `branch`**. Rows whose `branch` is null are counted once each. A branch that was rebuilt (a
  newer row of any status) is therefore not counted again, and two unshipped rows on the same branch count
  once. On the live DB today this gives **8**: there are 9 unshipped rows, and #14 is replaced by #16 on
  `factory/internal-spam-filter-into-scanner`.

## How the bridge derives `blocked` [R2]

`blocked = 1` when **either**:
- `status["github"]` is a dict and its `"ok"` is exactly `False` (`is False`). A missing or non-dict
  `github`, or `ok` set to `null`, `true`, `0` or `"false"`, does **not** count: an unknown result is not
  blocked, matching the daemon's `was.get("ok", True)`. Or:
- `_is_positive_number(status.get("unshipped"))`. A missing value, `0`, a negative number, a bool or a
  string does not count.

The other four fields are derived exactly as before.

## Features

1. **Endpoint fields.** `github` and `unshipped` in `/api/status`, following the rules above, with a test
   in `tests/test_web.py`.
2. **Bridge `blocked=`.** `build_line()` adds the fifth field. The pytest tests use a fixture,
   `tools/tests/fixtures/api_status_blocked.json`, whose keys match the real endpoint's keys exactly.
   `tests/test_web.py` checks this, so the mock cannot drift from the real response the way the
   `last_finished` mock did.
3. **Firmware parse and mode.** `app_status_t.blocked`, the parser key, `APP_MODE_BLOCKED` placed between
   `DAEMON_DOWN` and `FAILED`, the magenta blink, and `app_mode_name` returning `"BLOCKED"`. `src/` needs no
   changes beyond whatever `main.c` logs (it already logs the mode name).
4. **Tests updated, not deleted.** Every existing exact-line assertion gains ` blocked=0`. The reference
   model behind `host/test_acceptance.c` learns the new key and priority row, so the differential fuzz
   still compares like with like.
5. **Docs.** The README colour table, line protocol, check-on-the-board list, and "how to clear magenta"
   (below).

## Acceptance criteria

Run from the project folder unless a criterion says "repo root". "The core tests" means the CTest command
in AGENTS.md. "The bridge tests" means `python -m pytest tools -q`.

**Build and suites**

1. `pio run` finishes with `SUCCESS`, and the log has no `warning:` lines from `core/` or `src/`.
2. The core tests pass: `core` and `acceptance` both pass, and CTest exits 0.
3. The bridge tests pass, and pytest reports **at least 380** tests (365 today plus the new ones).
4. From the repo root, `python -m unittest discover -s tests -p test_web.py` passes with at least 8 tests
   (7 today).
5. `grep -rE "esp_|freertos|driver/" core/` still prints nothing.

**Parser (host/test_core.c)**

6. `S running=0 paused=0 failed=0 daemon=1 blocked=1` parses with blocked=1 and the other four fields as
   written. `... blocked=0` parses with blocked=0.
7. `S running=1` (no `blocked`) parses with blocked=0. The existing default checks (paused=0, failed=0,
   daemon=1) still hold.
8. Each of these is rejected and leaves `*out` untouched: `S blocked=2`, `S blocked=`, `S blocked`,
   `S blocked=10`, `S blocked=x`.
9. `S running=1 limited=1 foo=bar` still parses (unknown keys are still ignored), with blocked=0.

**Mode and colour (host/test_core.c)**

10. Each case below is fed at t=1000 and read at t=1100:
    `daemon=0 blocked=1 failed=1` → `DAEMON_DOWN`.
    `blocked=1 failed=1 paused=1 running=1` → `BLOCKED`.
    `blocked=1 running=1` → `BLOCKED`.
    `blocked=0 failed=1` → `FAILED`.
    `blocked=1` with no valid line for 30 s (read at t=31000) → `STALE`.
11. Blocked blink: the colour is `(120,0,120)` at t%4000 = 0, 1, 1999 and `(0,0,0)` at 2000, 3999, using
    t = 40000, 40001, 41999, 42000, 43999 with the line refreshed so it is not stale. At t = 0xFFFFFFFF
    (0xFFFFFFFF % 4000 = 3295) the colour is off, given a valid line fed at 0xFFFFF000.
12. `app_mode_name(APP_MODE_BLOCKED)` is `"BLOCKED"`. All seven mode names are distinct.
13. The existing tests 12–18 (stale, timer, wrap, priority, daemon blink, running pulse) still pass, using
    the same values as before.
14. `host/test_acceptance.c`: the differential fuzz's reference model and generator include `blocked`
    (valid values, bad values, and missing), and the fuzz still runs at least 200,000 lines with zero
    mismatches.

**Bridge (tools/tests)**

15. The fixture `tools/tests/fixtures/api_status_blocked.json` has `"github": {"ok": false, "checked": "..."}`
    and `"unshipped": 9`, `board.running = 1` and a fresh heartbeat (the test sets it relative to `now`).
    `build_line` on it gives exactly `S running=1 paused=0 failed=0 daemon=1 blocked=1\n`.
16. Each half on its own gives `blocked=1`: `github.ok = false` with `unshipped = 0`, and `github.ok = true`
    with `unshipped = 1`.
17. Each of these gives `blocked=0`: `github.ok = true` with `unshipped = 0`; `github` missing;
    `github = null`; `github = {}`; `github.ok = null`; `github.ok = "false"`; `github.ok = 0`;
    `github = "bad"`; `unshipped` missing, `-3`, `true`, `"9"`, `null`.
18. The idle payload from the first release's criterion 20 now gives exactly
    `S running=0 paused=0 failed=0 daemon=1 blocked=0\n`. Every existing exact-line assertion in the three
    test files is updated to 5 fields; none is deleted.
19. Every line `build_line` returns, across all bridge tests, is at most 64 characters before `\n`, ends
    with `blocked=0\n` or `blocked=1\n`, and has its five keys in protocol order. Add one test that checks
    this for every payload the tests use, or a parametrised equivalent.
20. CLI: `python tools/status_bridge.py --once --dry-run` against a local fake HTTP server that serves the
    fixture (as the existing CLI tests do) prints the line from criterion 15 and exits 0.

**Endpoint (repo root, tests/test_web.py)**

21. With kv `github:auth` = `{"ok": false, "detail": "x", "checked": "2026-12-19T14:30:56+00:00"}`,
    `/api/status` returns `github == {"ok": false, "checked": "2026-12-19T14:30:56+00:00"}` and has no
    `detail`. With the key missing it returns `{"ok": null, "checked": null}`.
22. `unshipped` counting, with builds created in this order on a fresh DB: #1 branch A `unshipped`,
    #2 branch A `unshipped`, #3 branch B `unshipped`, #4 branch B `pass` with a `pr_url`, #5 branch C
    `unshipped`, #6 `branch=None` `unshipped`. The result is `unshipped == 3` (A once, B superseded, C, and
    the null-branch row). With no builds it is `0`.
23. Shape lock: the set of top-level keys of `/api/status` equals the set of keys in
    `projects/internal/factory-status-light/tools/tests/fixtures/api_status_blocked.json`, and the keys of
    `github` match too. The test reads the fixture by a path relative to the repo root. The existing keys
    `version, paused, heartbeat, agents, board, limited` are still present.

**Docs**

24. The README colour table has the magenta row in position 3, with `(120,0,120)`, "2 s on, 2 s off" and
    `blocked=1`. The protocol section shows the 5-field line and says that `blocked` defaults to 0.
25. The README has a "Clearing magenta" note: run `gh auth login`, then wait up to 10 minutes for the
    daemon's next check to reship the builds (or ship them from the build page). It also says that a build
    whose shipping was skipped in config keeps the light magenta until it is shipped or rebuilt, and that
    magenta hides the blue "running" pulse.
26. The README says plainly that `failed=1` still can't fire, because `/api/status` has no `last_finished`
    [R1], and that the blocked colour has not been seen on a board.
27. `.factory/project.json` `commands.test` is unchanged. The README's Commands table gains a row for the
    endpoint test command from criterion 4.

## Check on the board (does not block the build; needs a person and a flashed devkit)

- **B8.** Typing `S blocked=1` + Enter in `pio device monitor` logs `ok BLOCKED`, and the LED blinks
  magenta slowly (2 s on, 2 s off). `S blocked=1 daemon=0` switches to the faster red blink.
- **B9.** Placed next to each other (flash one after the other), the magenta blink and the red blink can be
  told apart at a glance, by timing alone if colour isn't enough. If not, tune `APP_COLOUR_MAGENTA` in
  `status.h` and its tests.
- **B10.** With the bridge running from a merged factory and the GitHub token invalid, the light goes
  magenta within about 2 s. After `gh auth login` and the daemon's reship, it goes back to green or blue
  within about 10 min.
- B1 to B7 from the first release are still open.

## Out of scope (reviewer: do not ask for these)

- Adding `last_finished` to `/api/status`, so that `failed=1` can fire. That is a real gap, but a separate
  job; this release only documents it (criterion 26).
- A "dismiss" or "mark seen" action for unshipped builds on the dashboard, or a timeout that clears
  magenta by itself.
- Separate colours for "signed out" and "unshipped"; a count of blocked builds shown on the LED.
- Running `--once --dry-run` against the live dashboard as an acceptance check. The live install runs
  `main`, which won't have the new fields until this is merged. Run it after merging, as part of B10.
- Changes to `src/` drivers, pins, the serial link, the backoff, or the 30 s stale rule.
- Colour-blindness testing beyond the timing difference.

## Task list for the builder

1. **`core/`**: add `blocked` to `app_status_t` and the parser, add `APP_MODE_BLOCKED` between
   `DAEMON_DOWN` and `FAILED`, add `APP_BLOCKED_PERIOD_MS` and `APP_COLOUR_MAGENTA` and the colour case,
   add the name, and update the protocol comment in `status.h`. Add the criteria 6–12 tests to
   `host/test_core.c`, and update the reference model and generator in `host/test_acceptance.c` (criterion 14).
2. **`factory/web/app.py`** (repo root): add `github` and `unshipped` to `api_status()`. Keep the counting
   rule in a small helper so it is easy to test. Add criteria 21–23 to `tests/test_web.py`.
3. **`tools/status_bridge.py`**: derive `blocked`, emit the fifth field, update the docstring. Add the
   fixture and the criteria 15–20 tests. Update the existing exact-line assertions (criterion 18).
4. **Docs**: README (criteria 24–27) and the B8–B10 board checks. Add a line to `GATES.md` if it tracks
   board checks.
5. **Verify**: run `pio run`, CTest, `pytest tools` and the web test, and paste the counts into
   `TESTS.md`. Report the result as "builds and passes the PC tests", not as working on the board.
