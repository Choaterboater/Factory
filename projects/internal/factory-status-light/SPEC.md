# SPEC: factory-status-light, release 3: how many builds need you (blink count + BOOT acknowledge)

Atlas, 2026-12-25. This builds on release 1 (`git show 4856383:projects/internal/factory-status-light/SPEC.md`)
and release 2, the magenta `blocked=1` (`git show de0182f:projects/internal/factory-status-light/SPEC.md`).
Everything in them stays: the protocol rules, the priority table, the 30 s stale timer, the serial link
and all of their tests. Based on `RESEARCH.md` (Scout, 2026-12-25); its recommendations are cited as
**[R1]** to **[R6]**.

## Dependency: read before building

- **Release 2 (build #17) is not on `main`.** It sits on this branch, `factory/internal-factory-status-light`,
  and its PR was never opened (`pr create failed: HTTP 401`). This release builds directly on that code
  (`unshipped_count()` and `github_auth()` in `factory/web/app.py`, `blocked` in core and the bridge).
  Nothing has to wait before writing code.
- **Shipping does depend on #17's fix.** `gh auth status` says the token is invalid, so this build will
  also end `unshipped` unless someone runs `gh auth login` first. Releases 2 and 3 ship as **one PR** from
  this branch. The README must say so (criterion 31).

## What it does and who it is for

Release 2's magenta blink says *that* something waits on the factory operator (the user), not *how much*.
One forgotten build and the whole factory stuck behind a dead token look the same. Today's live DB has
**19** branches whose newest build is `unshipped`, all for the same 401. This release puts a number on the
light. While "needs you" is showing, the LED blinks magenta once per unshipped or failed build, then
pauses. The 9th blink is long and means "9 or more", which in practice means "run `gh auth login`". The
dashboard gains a `failed_builds` count so that "failed" actually fires [R4]. The bridge sends the true
total as a new `count=` field. Pressing the devkit's **BOOT** button while the light is counting
acknowledges it: the light goes to a steady dim magenta, still visibly "needs you", until the count
**rises**. The board prints an `ACK count=<n>` line on the existing UART link, and the bridge reads and
logs it [R5]. It is for the factory operator, who wants a light that can be read from across the room and
that stops nagging once they have seen it.

## Language, framework, how it runs (unchanged except where noted)

- **Firmware:** C99, PlatformIO + ESP-IDF, `esp32-s3-devkitc-1`. Logic in `core/` (no ESP-IDF headers),
  hardware in `src/`. Build with `pio run`. In PowerShell on this PC, set
  `$env:GIT_CEILING_DIRECTORIES="C:/Users/choat"` first.
- **Core tests:** CMake + CTest in `host/` (`core` and `acceptance`). New tests go in `host/test_core.c`,
  named `test_r3_NN_...` after the criterion number below.
- **Bridge:** Python 3.10+, `tools/status_bridge.py`. Tests: `python -m pytest tools -q`. Put new tests in
  `tools/tests/test_count_ack.py`.
- **Dashboard endpoint:** `factory/web/app.py` at the **repository root**
  (`D:\factory\worktrees\internal-factory-status-light`). It gets one additive key. Its test goes in
  `tests/test_web.py` as `unittest.TestCase` methods, run from the repo root with
  `python -m unittest discover -s tests -p test_web.py`.
- `.factory/project.json` commands do not change.

## The line protocol: what changes [R1]

```
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1> count=<0..99>\n
```

- `count` becomes the sixth **known** key. Its value must fully match `0|[1-9][0-9]?` (0 to 99, no
  leading zero, no sign). Anything else (`100`, `07`, `-1`, `x`, empty) rejects the whole line, as for
  the other known keys.
- A line **without** `count` is still valid. `app_status_t.count` is then `APP_COUNT_NONE` (`0xFF`), and
  the light behaves exactly like release 2 (slow blink). Old firmware ignores `count` as an unknown key.
  Mixed versions are safe both ways.
- The bridge **always** sends all six fields in that order. The longest line,
  `S running=1 paused=1 failed=1 daemon=1 blocked=1 count=99`, is **57** characters, under the 64 limit.

## The endpoint: one new field [R4]

`api_status()` gains `"failed_builds": <int ≥ 0>`, computed by a new helper `failed_builds_count(conn)` next
to `unshipped_count()`. Rule: take the **20 newest** rows of `builds` (by `id`) whose `status` is `fail`
**or** `error`. Count a row only when no build with a higher `id` has the same non-null `branch`. Rows with
a null branch count once each. This is the same "newest of its branch" rule as `unshipped`. The DB uses
`fail` and `error`; there is no `failed` status. On a copy of the live DB taken while planning this gives
**0**, and `unshipped` gives **19**. Existing keys don't change.

## How the bridge derives `blocked` and `count`

- `n_unshipped` = `status["unshipped"]`, and `n_failed` = `status["failed_builds"]`. Each counts only if it
  is an `int` (not a `bool`) and > 0; any other value (missing, null, negative, float, string, bool)
  counts as 0.
- `count = min(99, n_unshipped + n_failed)`.
- `blocked = 1` when the GitHub check is exactly `ok is False` (unchanged), **or** `count > 0`. This is a
  change: a failed build with no unshipped ones now makes the light magenta.
- `running`, `paused`, `failed` (still read from `last_finished`, still the README's known gap) and
  `daemon` are unchanged.

## What the light shows (priority table, row 3 split in two)

| # | Condition | LED | Mode name |
|---|-----------|-----|-----------|
| 1 | no valid line yet, or 30 s without one | dim white, solid | `STALE` |
| 2 | `daemon=0` | red 1 s on / 1 s off | `DAEMON_DOWN` |
| **3a** | `blocked=1` and acknowledged | **dim magenta `(30,0,30)`, solid** | **`QUIET`** |
| **3b** | `blocked=1`, not acknowledged | magenta `(120,0,120)`, **counted blinks** (below) | `BLOCKED` |
| 4-7 | unchanged | | `FAILED`, `PAUSED`, `RUNNING`, `IDLE` |

**Counted blinks (row 3b).** The phase is `p = now_ms % app_blink_cycle_ms(count)`.

| `count` | cycle | LED is magenta when | otherwise |
|---------|-------|---------------------|-----------|
| `0` or `APP_COUNT_NONE` | 4000 ms | `now_ms % 4000 < 2000` (release 2's slow blink, unchanged) | off |
| 1 to 8 | `count*600 + 2000` ms | `p < count*600` and `p % 600 < 300` | off |
| 9 to 99 | 8000 ms | (`p < 4800` and `p % 600 < 300`) or `4800 <= p < 5700` | off |

So 1 to 8 builds give that many 300 ms flashes, 300 ms apart, then at least 2.3 s dark. 9 or more give 8
short flashes and a 900 ms long 9th flash, then 2.3 s dark. The long flash means "9 or more". Flash rate
is about 1.7 Hz, which can be counted and is faster than the 1 s daemon-down blink, so the two still
differ by rhythm [R2]. A count change can start mid-cycle; the next full cycle is correct.

New constants in `core/include/status.h`: `APP_COUNT_NONE 0xFFu`, `APP_COUNT_BLINK_CAP 9u`,
`APP_BLINK_SLOT_MS 600u`, `APP_BLINK_SHORT_ON_MS 300u`, `APP_BLINK_LONG_ON_MS 900u`,
`APP_BLINK_PAUSE_MS 2000u`, `APP_DEBOUNCE_MS 30u`, `APP_COLOUR_MAGENTA_DIM ((app_rgb_t){30, 0, 30})`.

## The acknowledge: rules [R3]

The ack state lives in `app_state_t` (`bool acked; uint8_t ack_count;`), so `app_state_init`'s zeroing
gives "not acknowledged". Let `c` be the status's count, with `APP_COUNT_NONE` read as 0.

- **Press** (`app_press_result_t app_status_press(app_state_t *, uint32_t now_ms)`): if
  `app_status_mode(state, now_ms) == APP_MODE_BLOCKED`, set `acked = true` and `ack_count = c`, and return
  `APP_PRESS_ACKED`. In any other mode (including `QUIET`, `STALE` and `DAEMON_DOWN`), change nothing and
  return `APP_PRESS_IGNORED`.
- **Every accepted line** (inside `app_status_feed`, after storing the status):
  - `blocked == 0` → `acked = false` (the problem is gone, so the next one blinks).
  - else if `acked` and `c > ack_count` → `acked = false` (a **new** build needs you: blink again).
  - else if `acked` → `ack_count = c` (a falling or equal count stays quiet, but lowers the mark, so a
    later rise is still caught).
- **No line** (STALE) leaves the ack alone. A bridge restart with the same count comes back `QUIET`.
- Rows 1 and 2 always win, acknowledged or not.
- A board reset forgets the ack and blinks again. That is accepted.

This deliberately differs from the job's "quiet until the count changes": a falling count does **not**
re-arm. Otherwise shipping builds one by one would re-blink at every ship. No ack expiry (see Out of scope).

**Ack line.** `int app_ack_format(char *buf, size_t size, uint8_t count)` writes `ACK count=<n>` (no
newline; `APP_COUNT_NONE` is written as 0) and returns its length. `main.c` prints it with
`printf("%s\n", buf)` plus `fflush(stdout)` (**not** `ESP_LOG`, so the line has no `I (…) tag:` prefix),
then logs `ESP_LOGI(TAG, "ack taken")` or `ESP_LOGI(TAG, "press ignored")`.

## The BOOT button [R6]

- `src/board.h`: `#define BOARD_BOOT_BUTTON_GPIO 0`, with a comment that GPIO0 is a strapping pin, the
  button is active low and needs the internal pull-up, and holding it **during reset** enters download
  mode. Add a matching row to `hardware/WIRING.md` in the same change.
- `src/button.c` / `button.h`, modelled on `led.c`: `esp_err_t button_init(void)` (input, pull-up, no
  interrupt, via `driver/gpio.h` `gpio_config`) and `bool button_pressed(void)` (`gpio_get_level == 0`).
  Add `button.c` and `esp_driver_gpio` to `src/CMakeLists.txt`.
- **Debounce in core:** `app_button_t { bool raw, stable; uint32_t changed_ms; }`.
  - `app_button_init(b, now_ms)` sets `raw = stable = true` (pressed) and `changed_ms = now_ms`, so a
    button held at boot gives no event.
  - `bool app_button_update(b, now_ms, pressed)`: if `pressed != raw`, set `raw = pressed` and
    `changed_ms = now_ms`. Then if `raw != stable` and `(uint32_t)(now_ms - changed_ms) >= 30`, set
    `stable = raw` and return `stable`. Otherwise return false.
  - The result: **true exactly once per press**, at the first sample at least 30 ms after the last
    bounce. `main.c` samples it every loop (10 ms).

## Features

1. **`failed_builds` in `/api/status`**, with a reference-model test in `tests/test_web.py`. The bridge
   fixture gains the key, so the existing shape test keeps both in step.
2. **Bridge `count=` and the wider `blocked`**, always six fields.
3. **Core: parse `count`, the blink encoder, the ack state machine, the button debounce and the ack line**,
   all with host tests. The acceptance fuzz's reference model learns `count`.
4. **Firmware wiring:** `button.c`, the GPIO0 pin in `board.h` and WIRING.md, and `main.c` calling
   debounce → press → `ACK` line.
5. **Bridge reads the board's `ACK` lines** without blocking, and logs them.
6. **Docs:** README colour table row 3, a "Counting the magenta blinks" section, protocol line, BOOT
   note, dependency note, and Check-on-the-board items.

## Acceptance criteria

Run from the project folder unless a criterion says "repo root". "Core tests" = the CTest command in
AGENTS.md. "Bridge tests" = `python -m pytest tools -q`.

**Build and suites**

1. `pio run` ends with `SUCCESS`, and the log has no `warning:` lines from `core/` or `src/`.
2. The core tests pass: `core` and `acceptance` both pass, and CTest exits 0. `test_core` prints a `pass`
   line for each `test_r3_NN` named in criteria 6 to 21.
3. The bridge tests pass with **at least 445** tests (430 today). No existing test function is deleted;
   exact-line expectations are updated only by appending ` count=<n>`.
4. Repo root: `python -m unittest discover -s tests -p test_web.py` passes with at least 14 tests (12
   today).
5. `grep -rE "esp_|freertos|driver/" core/` prints nothing.
6. `tools/tests/test_r2_docs.py` passes **unmodified** (`git diff de0182f -- tools/tests/test_r2_docs.py`
   is empty).

**Parser (host)**

7. `S running=0 paused=0 failed=0 daemon=1 blocked=1 count=18` parses with count 18 and the other five
   fields as written. `count=0` → 0, `count=99` → 99, `count=9` → 9.
8. `S blocked=1` (no `count`) parses with `count == APP_COUNT_NONE`, and the release 1/2 defaults still
   hold.
9. Each of these is rejected and leaves `*out` untouched: `S count=100`, `S count=07`, `S count=-1`,
   `S count=`, `S count`, `S count=x`, `S count=1.0`.
10. The 57-character line in "The line protocol" is accepted by the accumulator and the parser.

**Blink encoder (host)**

11. `app_blink_cycle_ms` returns 0 for counts 0 and `APP_COUNT_NONE`; 2600 for 1; 3200 for 2; 6800 for 8;
    8000 for 9, 18 and 99.
12. Scanning `p` from 0 to cycle−1 one ms at a time with `app_blink_on(count, p)`, the on/off edges are
    exactly: count 1 → `[0 on, 300 off]`; count 2 → on at 0 and 600, off at 300 and 900; count 8 → on at
    `0,600,…,4200`, off at `300,900,…,4500`; counts 9, 18 and 99 → on at `0,600,…,4200` and `4800`, off at
    `300,…,4500` and `5700`. The number of rising edges is 1, 2, 8, 9, 9 and 9, and the total on-time in ms
    is 300, 600, 2400, 3300, 3300 and 3300.
13. Through `app_status_colour`: fed `blocked=1 count=3` at t=10000 and read at t=10000 + k, the colour is
    `(120,0,120)` where `app_blink_on(3, (10000+k) % 3800)` is true and `(0,0,0)` otherwise, for every k in
    0..7599. Fed `blocked=1 count=0`, and separately `blocked=1` with no count, the colour matches release
    2's 4000 ms rule at t = 12000, 13999, 14000 and 15999.

**Priority and ack (host)**

14. Fed at t=1000 and read at t=1100: `daemon=0 blocked=1 count=5` → `DAEMON_DOWN`; `blocked=1 count=5
    running=1 failed=1` → `BLOCKED`; `blocked=0 count=0 running=1` → `RUNNING`. `app_mode_name(APP_MODE_QUIET)`
    is `"QUIET"`, and all eight mode names are distinct.
15. Press: after `blocked=1 count=5` at t=1000, `app_status_press(t=1100)` returns `APP_PRESS_ACKED`. The
    mode is then `QUIET`, and the colour is `(30,0,30)` at every t from 1100 to 9100 in 100 ms steps. A
    second press returns `APP_PRESS_IGNORED`.
16. Press is ignored, and later lines behave as if it never happened, when the mode is `IDLE`, `RUNNING`,
    `STALE` (no line yet, and 30 s after a `blocked=1` line), or `DAEMON_DOWN`.
17. Re-arm on rise: ack at 5, then `count=5` → `QUIET`, `count=6` → `BLOCKED`. Ack at 19, then `count=99`
    → `BLOCKED`, even though both show 9 blinks.
18. Falling count stays quiet: ack at 5, then `count=3` → `QUIET`, `count=4` → `BLOCKED` (the mark
    dropped to 3). Ack at 2, then `count=0 blocked=1` → `QUIET`, then `count=1` → `BLOCKED`.
19. Clear on `blocked=0`: ack at 5, then `blocked=0 count=0` → `IDLE`, then `blocked=1 count=5` →
    `BLOCKED`. Ack at 5 with no further line for 30 s → `STALE`. Then `blocked=1 count=5` → `QUIET`.
    Ack at 5, then `daemon=0 blocked=1 count=5` → `DAEMON_DOWN`, then `daemon=1 blocked=1 count=5` →
    `QUIET`.
20. `app_ack_format` with count 18 writes `ACK count=18` and returns 12. With 0 it writes `ACK count=0`,
    with `APP_COUNT_NONE` `ACK count=0`, and with 99 `ACK count=99`. With `size` 5 it writes no more than 5
    bytes including the NUL.

**Debounce (host)**

21. With samples every 10 ms: `app_button_init(0)`, released from t=0 → no event through t=990 (it settles
    released at 30). Pressed from t=1000 → the only `true` is at t=1030. Released from t=2000 → no event.
    Bounce pressed 3000, released 3010, pressed from 3020 → the only `true` is at 3050. A one-sample press
    at 5000 (released at 5010) → no event. Held pressed from `init` onward → no event ever. Wrap: stable
    released, then pressed at `0xFFFFFFF0` → `update(0x0000000D)` false, `update(0x0000000E)` true.

**Acceptance fuzz (host)**

22. `host/test_acceptance.c`'s reference model knows `count` (rule `0|[1-9][0-9]?`, default
    `APP_COUNT_NONE`), its generator emits `count=` tokens, and the summary line reports
    `0 mismatches` with more than 1,000 accepted lines carrying a count.

**Endpoint (repo root, tests/test_web.py)**

23. `failed_builds` is 0 on an empty DB. With builds (branch, status) = (A,fail), (A,error), (B,fail),
    (B,pass), (C,error), (None,fail), it is **3** (A once, B superseded, C, null). Adding (C,running) then
    gives 2.
24. 25 `fail` builds on distinct branches → `failed_builds` 20.
25. 300 seeded random histories (statuses drawn from `fail`, `error`, `unshipped`, `pass`, `running`)
    match a reference written from the rule in "The endpoint", not from the helper's SQL.
26. The status-light fixture has a `failed_builds` key, and the existing shape test
    (`set(body) == set(fixture)`) passes, plus `isinstance(body["failed_builds"], int)`.

**Bridge (tools/tests/test_count_ack.py)**

27. `build_line` gives `... blocked=1 count=19` for `unshipped: 19, failed_builds: 0`; `count=99` for
    150 + 0; `count=5` for 3 + 2; `blocked=1 count=1` for `unshipped: 0, failed_builds: 1` with GitHub ok;
    `blocked=0 count=0` when both are 0 and GitHub is ok; `blocked=1 count=0` for `github.ok false` with
    both 0. Each of `-1`, `2.0`, `"3"`, `true`, `null` and a missing key counts as 0.
28. `conftest.py`'s line check now requires the six-field form
    `S running=[01] paused=[01] failed=[01] daemon=[01] blocked=[01] count=(0|[1-9][0-9]?)\n`, ≤ 64
    characters. Every in-process line still passes through it.
29. `SerialLink.read_acks()` against a fake serial (`in_waiting`, `read`): bytes
    `b"I (5) status-light: ack taken\r\nACK count=18\r\nACK cou"` give `[18]`, then `b"nt=3\n"` gives `[3]`.
    `b"xACK count=4\n"`, `b"ACK count=100\n"` and `b"I (1) x: ACK count=4\n"` give `[]`. `in_waiting == 0`
    calls no `read`. A buffered partial line longer than 256 bytes is dropped. An `OSError` from `read`
    closes the port and returns `[]` without raising.
30. In `run()` with a fake serial that has `ACK count=7\n` waiting, stderr gets
    `status_bridge: board acknowledged count=7` after that poll's line is written. Polling never waits on
    the serial read (the fake's `read` is called only with `n <= in_waiting`). `--dry-run` never reads.

**Docs**

31. README: the colour table still has 7 rows. Row 3 also mentions the counted blinks and the `QUIET` dim
    magenta `(30,0,30)`. A `### Counting the magenta blinks` section explains: one flash per
    unshipped-or-failed build, a long 9th flash = "9 or more", that 9+ usually means `gh auth login`, the
    BOOT press, the re-arm-on-rise rule, and to press BOOT only after the light is on (holding it through
    a reset enters download mode). The protocol section shows the six-field line. A note says releases 2
    and 3 ship together and need `gh auth login` first. **Status** says release 3 builds and passes the PC
    tests and has not been seen on a board.
32. `src/board.h` defines `BOARD_BOOT_BUTTON_GPIO 0`, and `hardware/WIRING.md` has a row for GPIO 0. The
    README's "Check on the board" list contains B11 to B15 below.

## Check on the board (does not block the build)

- **B11.** `S blocked=1 count=3` in `pio device monitor` → 3 short magenta flashes, then a pause,
  repeating; `count=18` → 8 short and 1 long. Countable at a glance from across the room for 1, 5 and 9+.
- **B12.** Pressing BOOT while counting → steady dim magenta, and the monitor shows a bare `ACK count=3`
  line plus `ack taken`. Pressing again → `press ignored`.
- **B13.** After the ack, `count=4` → blinking again; `count=2` → stays dim.
- **B14.** With the bridge running, a BOOT press shows `board acknowledged count=<n>` in the bridge's
  stderr within one poll (about 2 s).
- **B15.** Holding BOOT and pressing RESET enters download mode (expected). A BOOT press after boot does
  not reset or reflash anything. Dim magenta `(30,0,30)` can be told apart from off and from dim white.
  If not, tune `APP_COLOUR_MAGENTA_DIM` and its tests.

## Out of scope

- Forwarding the ack to the dashboard or the factory DB; the bridge only logs it.
- An ack expiry or re-nag timer (PagerDuty-style). Considered, but not chosen: `QUIET` stays visibly
  magenta, so nothing is hidden.
- Fixing `failed=1` / `last_finished` (the README's known gap). `failed_builds` feeds `count` and
  `blocked` only.
- Separate looks for "unshipped" and "failed", or for "signed out" versus "builds waiting".
- Anchoring the blink cycle to the moment the count changed (a mid-cycle start is accepted).
- Keeping the ack across a board reset (no NVS).
- Changing the daemon's reship logic, or fixing the GitHub token.

## Task list for the builder (Volt)

1. Endpoint: `failed_builds_count()` and the `failed_builds` key in `factory/web/app.py`; add
   `"failed_builds": 1` to `tools/tests/fixtures/api_status_blocked.json`; tests for criteria 23-26 in
   `tests/test_web.py`.
2. Core: `count` in `app_status_t` and the parser; `app_blink_cycle_ms` and `app_blink_on`; `APP_MODE_QUIET`,
   the ack fields, `app_status_press`, the feed rules and the colour; `app_ack_format`; `app_button_t`.
   Tests `test_r3_07` … `test_r3_21` in `host/test_core.c`. Teach `host/test_acceptance.c` `count` (22).
3. Firmware: `src/button.c/.h`, `BOARD_BOOT_BUTTON_GPIO`, the WIRING.md row, `src/CMakeLists.txt`
   (`button.c`, `esp_driver_gpio`), and `main.c` (init, debounce each loop, press → `ACK` line + log).
   `pio run` clean.
4. Bridge: `count` and the wider `blocked` in `build_line`; `SerialLink.read_acks()` and the log in
   `run()`; update the six-field `conftest.py` check; append ` count=<n>` to existing exact-line
   expectations; give the existing fake serials `in_waiting = 0` / `read`; new `test_count_ack.py`.
5. README and docs (criteria 31-32), then run all four suites, and `pio run`. Record the numbers in the
   README's test-results section under "Release 3, builder's results", saying "builds and passes the PC
   tests".
6. Before handing off, `git -C D:\factory\worktrees\internal-factory-status-light status --short -- factory tests`
   must list only `factory/web/app.py` and `tests/test_web.py`, and both must be committed with the build.
