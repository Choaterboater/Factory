# factory-status-light

**Factory status light on an ESP32-S3.** The devkit's onboard RGB LED shows what the factory is doing.
The board stays plugged into the PC over USB. A small Python script, `tools/status_bridge.py`, polls the
factory dashboard (`http://127.0.0.1:8765/api/status`) every 2 s and writes one text line per poll to
the board's serial port; the firmware parses each line and sets the LED. No Wi-Fi, no credentials.

Customer: **internal** · Template: `firmware-esp32` (ESP32-S3, PlatformIO + ESP-IDF)

**Status:** builds and passes the PC tests. Nobody has flashed a board yet, so neither the first
release's colours nor the release 2 magenta "needs you" blink have been seen on real hardware; see
[Check on the board](#check-on-the-board). Release 3 (counted magenta blinks and the BOOT acknowledge)
also builds and passes the PC tests, and has not been seen on a board either.

**Releases 2 and 3 ship together.** Release 2 (build #17) never reached `main`: its PR could not be
opened because the factory's GitHub token is invalid (`pr create failed: HTTP 401`). Release 3 is built
on top of it on the same branch, `factory/internal-factory-status-light`, and both go out as one PR. Run
`gh auth login` on the factory PC first, or this build ends `unshipped` too (on 2026-12-25 `gh auth
status` still said "The token in default is invalid").

The PR must also carry two files at the repository root, `factory/web/app.py` (the `failed_builds` and
`unshipped` counts in `/api/status`) and `tests/test_web.py`. The factory's automatic ship only stages
`projects/internal/factory-status-light/`, so commit those two on the branch as well, as was done by
hand in `dc4f600` last round. Without them the bridge never sees a count and the light never turns magenta.

## What the colours mean

Checked top to bottom; the first match wins.

| Colour | Meaning | Line that causes it |
|--------|---------|---------------------|
| Dim white `(12,12,12)`, solid | No valid line yet, or none for 30 s (bridge stopped, dashboard down) | (nothing) |
| Red `(150,0,0)`, slow blink (1 s on, 1 s off) | PC is talking but the factory daemon has stopped (heartbeat over 120 s old) | `daemon=0` |
| Magenta `(120,0,120)`, **counted blinks**: one 300 ms flash per build that needs you, then a 2 s pause (see [Counting the magenta blinks](#counting-the-magenta-blinks)); with no count, slower blink (2 s on, 2 s off). After a BOOT press: dim magenta `(30,0,30)`, solid (`QUIET`) | **Needs you:** GitHub is signed out, or builds are waiting to be shipped or have failed | `blocked=1` (with `count=<n>`) |
| Red `(150,0,0)`, solid | The last finished build failed | `failed=1` |
| Amber `(120,50,0)`, solid | The factory is paused | `paused=1` |
| Blue `(0,0,255)`, pulsing (2 s triangle, brightness 20 to 255) | An agent is running a task | `running=1` |
| Green `(0,60,0)`, solid | Idle | all zero |

The magenta blink runs at half the speed of the daemon-down red blink, so the two can be told apart by
timing as well as by colour. The counted flashes (about 1.7 per second, in a group followed by a 2 s
pause) also have a different rhythm from the even 1 s on, 1 s off red blink.

### Counting the magenta blinks

While the light says "needs you", it gives **one flash per** build that waits on you: each unshipped
build plus each failed build (the dashboard's `unshipped` and `failed_builds`, newest build of each
branch, among the newest 20). Count the flashes in a group, then a pause of at least 2 s, then it repeats.

- 1 to 8 builds: that many short flashes (300 ms on, 300 ms off).
- **9 or more** builds: 8 short flashes and then one long flash (900 ms). The long last flash means
  "9 or more". In practice 9+ almost always means the GitHub login has expired and nothing can ship: run
  `gh auth login` (see [Clearing magenta](#clearing-magenta)).
- Magenta with the old slow blink (2 s on, 2 s off) means "signed out, no builds counted", or a bridge
  from release 2 that sends no count.

**Acknowledge with BOOT.** Once you have seen the count, press the devkit's **BOOT** button. The light
goes to a steady dim magenta `(30,0,30)` (`QUIET`): still visibly "needs you", but no longer blinking. The
board prints `ACK count=<n>` on the serial link and the bridge logs `board acknowledged count=<n>`.

- The light blinks again only when the count **rises** (a new build needs you). A falling count, as you
  ship builds one by one, stays quiet; the light remembers the lowest count since the press, so a later
  rise is still caught.
- When nothing needs you any more (`blocked=0`) the acknowledge is cleared, and the next problem blinks.
- "No data" (dim white) and "daemon stopped" (red blink) always show, acknowledged or not. A board reset
  forgets the acknowledge and the light blinks again.
- A press while the light is not counting does nothing (the board logs `press ignored`).
- Press BOOT only **after** the light is on. GPIO0 is a strapping pin: holding BOOT while the board resets
  (or while pressing RESET) enters download mode, and the light stays dark until you reset it again.

### Clearing magenta

Magenta means the factory finished work but can't hand it over without you. The bridge sends
`blocked=1` when the dashboard's stored GitHub login check (kv `github:auth`) says `ok: false`, or when
`/api/status` reports `unshipped` > 0 (the newest build of a branch is `unshipped`, among the newest 20)
or, from release 3, `failed_builds` > 0 (the newest build of a branch is `fail` or `error`, same window).
A failed build clears when its branch is rebuilt.

1. Run `gh auth login` on the factory PC.
2. Wait up to 10 minutes: the daemon re-checks the login every 10 minutes and then reships the unshipped
   builds by itself. Or ship them straight away from each build's page on the dashboard. If the light is
   magenta while GitHub is already signed in, the daemon won't reship anything by itself: ship each
   `unshipped` build from its page.

A build whose shipping was **skipped in config** (not refused by GitHub) is also `unshipped`. It keeps
the light magenta until it is shipped from its build page or the branch is rebuilt; logging in does not
clear it.

While the light is magenta it hides the blue "running" pulse (and solid red and amber): act first, then
the light goes back to showing what the factory is doing. Only "no data" (dim white) and "daemon stopped"
(fast red blink) rank above it.

### Known gap: `failed=1` still can't fire

The bridge reads "the last build failed" from a `last_finished` field, but `/api/status` has no
`last_finished` field, so solid red never shows in practice. The tests pass only because their mocked
payloads include it. Adding it to the endpoint is a separate job. The `blocked` fields don't have this
problem: this release adds `github` and `unshipped` to `/api/status` in `factory/web/app.py`, and a test
at the repository root (`tests/test_web.py`) checks that the endpoint's keys match the bridge tests'
fixture (`tools/tests/fixtures/api_status_blocked.json`).

## Commands

Run from this folder. On this PC, in PowerShell, set `$env:GIT_CEILING_DIRECTORIES="C:/Users/choat"`
before `pio run` (the home folder is an empty git repo and breaks the ESP-IDF build otherwise).

| Task | Command |
|------|---------|
| Install | `pio pkg install` and `python -m pip install -r tools/requirements.txt` |
| Build firmware | `pio run` |
| Core tests (PC) | `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` |
| Bridge tests (PC) | `python -m pytest tools -q` |
| Dashboard endpoint test (from the repo root, `D:\factory\worktrees\internal-factory-status-light`) | `python -m unittest discover -s tests -p test_web.py` |
| Flash and watch the log | `pio run -t upload -t monitor` |
| Run the bridge | `python tools/status_bridge.py --port COM5` |
| One poll, print the line | `python tools/status_bridge.py --once --dry-run` |

The PC tests need CMake, a C compiler (MSVC, gcc or clang) and Python with `pytest` and `pyserial`.
They do not need the board or a running factory. CTest runs three programs (`core`, `acceptance`,
`acceptance_r3`); the bridge suite takes about 35 s and the endpoint test about 18 s.

### Running the bridge

```sh
python tools/status_bridge.py --port COM5            # or set STATUS_LIGHT_PORT=COM5
python tools/status_bridge.py --port COM5 --interval 2 --url http://127.0.0.1:8765/api/status
```

Close `pio device monitor` first: only one program can hold the COM port. The bridge keeps the port
open, reconnects with backoff (2, 4, 8, 16, 30 s) if the board is unplugged, and sends nothing while
the dashboard is unreachable, so the light goes dim white after 30 s. Ctrl+C stops it.

### Use the port marked UART

The DevKitC-1 has two USB-C ports. Plug into the one marked **UART** (the USB-to-UART bridge, UART0 on
GPIO43/44) and give its COM port to the bridge. Do not use the port marked **USB** (the chip's native
USB-Serial-JTAG): opening that port from the PC resets the chip, so the light would reboot every time
the bridge starts. The bridge also opens the UART port with DTR and RTS held low so the auto-reset
circuit is not triggered.

### The line protocol

```
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1> count=<0..99>\n
```

A line is at most 64 characters before `\r\n` (the longest the bridge sends is 57). The bridge always
sends all six fields in this order. Missing keys default to `running=0 paused=0 failed=0 daemon=1
blocked=0`, and a missing `count` means "no count" (the release 2 slow blink); unknown keys are ignored,
so the bridge can add fields later. `count` is `unshipped + failed_builds`, capped at 99, and must be
written `0` to `99` with no leading zero or sign. Mixing versions is safe: firmware from the first release
ignores `blocked`, release 2 firmware ignores `count`, and this firmware reads an old 4-field line as
`blocked=0` and a 5-field line as "no count". Anything else (wrong first word,
a value other than `0`/`1` for a known key, a token without `=`, an over-long line) is rejected and
changes nothing, not even the 30 s timer. The firmware logs `ok <STATE>` or `bad line` for each line.

In the other direction the board sends one kind of line the bridge reads: `ACK count=<n>` on its own
line (no log prefix) after a BOOT press that acknowledged the count. The bridge reads it without waiting,
once per poll, and only logs it; everything else the board prints is ignored.

## Test and review results

From [TESTS.md](TESTS.md) and [REVIEW.md](REVIEW.md) (Sentinel, 2026-12-18): **PASS** on all 32 SPEC
criteria on the PC. Nothing has been run on a board.

- `pio run`: SUCCESS, no warnings, after a clean build.
- Core tests: 2/2 CTest programs pass (`core` and `acceptance`; the acceptance one includes a
  200,000-line differential fuzz of the parser, the 32-bit ms wrap-around and the pulse/blink).
- Bridge tests: 365 passed. That covers the builder's unit tests, 20 black-box CLI tests, and 303 serial
  link tests (300 of them seeded random unplug/reopen scripts checked against a model of the backoff rule).
  Planted bugs (DTR/RTS set after `open()`, backoff never resetting, port not closed on error, port reopened
  every poll, `failed` read from `board.failed`) were each caught by the tests.
- Re-run for this release on 2026-12-18: `pio run` SUCCESS, CTest 2/2, pytest 365 passed, and
  `python tools/status_bridge.py --once --dry-run` against the live dashboard printed
  `S running=1 paused=0 failed=0 daemon=1`.

Release 2 (`blocked=1`), Herald's re-run on 2026-12-19 after the final edit, with the commands above:
`pio run` SUCCESS; CTest 2/2 from a fresh `host/build`; `python -m pytest tools -q` **430 passed**
(about 16 s); repo root `python -m unittest discover -s tests -p test_web.py` **12 passed**. Sentinel's
[TESTS.md](TESTS.md) and [REVIEW.md](REVIEW.md) give **PASS** on all 27 release-2 SPEC criteria; B8-B10
need a board. Sentinel's additions over the builder's numbers below: 5 README checks in
`tools/tests/test_r2_docs.py` (they fail if the colour table, protocol line or "Clearing magenta" note
lose their key phrases) and a 300-history reference-model test of the `unshipped` count in
`tests/test_web.py`. On a read-only copy of the live `factory.db`, the endpoint code gave `unshipped` 8
and `github.ok` false, so the light would be magenta today once this is merged.

**Release 3, final re-run (Herald, 2026-12-25, after the last edit, with the commands above):** `pio run`
SUCCESS (RAM 4.9 %, flash 2.7 %); CTest **3/3** from a fresh `host/build` (`core`, `acceptance`,
`acceptance_r3`); `python -m pytest tools -q` **523 passed**, 0 skipped (about 35 s); from the repo root,
`python -m unittest discover -s tests -p test_web.py` **15 tests OK** (about 18 s). Nothing was run on a
board.

Release 3, Sentinel's [TESTS.md](TESTS.md) and [REVIEW.md](REVIEW.md) (2026-12-25): **PASS** on all 32
release-3 SPEC criteria on the PC; B11-B15 need a board.

- Sentinel added `host/test_acceptance_r3.c` (CTest `acceptance_r3`): 4,000 random runs of 120 actions
  (status lines, count up/down, BOOT presses, waits across the 30 s stale edge and the 32-bit ms wrap)
  checked against a reference written from the SPEC tables. Last run: 480,000 steps, 32,629 acks,
  13,262 re-arms, 0 mismatches. It also checks the blink encoder for every count 0-99 at every phase, the
  `ACK` line for every buffer size 1-20, and 2,000 random bouncy button traces.
- Sentinel added `tools/tests/test_acceptance_r3.py` (30 tests). These run the real
  `--once --dry-run` command against a fake dashboard, fuzz `read_acks` with 1,500 random board outputs
  cut into random chunks, and use a strict fake serial port that fails if the bridge ever blocks on a read.
- Planted bugs: 7 in `core/` and 7 in the bridge, and the tests caught all 14. Two examples: a falling
  count that re-arms the blink, and the ack being read before the status line is written.
- On a read-only copy of the live `factory.db`, `unshipped` was 18 and `failed_builds` 0. Once this is
  merged, the light would show 8 short flashes and 1 long one ("9 or more").
- Review "Later" items (not fixed, none affects the light in practice): `failed_builds_count` runs two
  queries without a transaction, so the count can be off by one for one poll; `read_acks` keeps buffering
  bytes while it discards an over-long line (harmless); dim magenta `(30,0,30)` may be hard to tell from
  off on the real LED (B15).

Release 3, builder's results (Volt, 2026-12-25), builds and passes the PC tests:

- `pio run`: SUCCESS, no `warning:` lines from `core/` or `src/` (adds `src/button.c` and
  `esp_driver_gpio`).
- Core tests: CTest 2/2. `test_core` runs 37 named tests (15 new, `test_r3_07` to `test_r3_21`: the
  `count` parser, the blink encoder edge by edge, the counted-blink colour, the ack state machine, the
  `ACK` line and the BOOT debounce including the 32-bit wrap). The acceptance fuzz's reference model now
  knows `count`: 200,000 lines, 0 mismatches, 8,062 accepted lines with a count.
- Bridge tests: **493 passed** (new: `tools/tests/test_count_ack.py`; `conftest.py` now requires
  the six-field line). `tools/tests/test_r2_docs.py` is unchanged.
- Repo root: `python -m unittest discover -s tests -p test_web.py` **15 passed** (3 new, for
  `failed_builds`).
- Changed release 2 tests, on purpose: exact lines gained ` count=<n>`; the fixture gained
  `failed_builds: 1`, so its line ends `blocked=1 count=10`; `test_blocked.py`'s helper sets
  `failed_builds` to 0 so the release 2 cases still test only `github` and `unshipped`; and an
  `unshipped` of `0.5` moved from "blocks" to "does not block", because the SPEC now counts only whole
  numbers.
- Not run: anything on a board (B11 to B15), and `--once --dry-run` against the live dashboard, which
  runs `main` and has neither `unshipped` nor `failed_builds` until this branch is merged.

Release 2, builder's results (Volt, 2026-12-19), builds and passes the PC tests:

- `pio run`: SUCCESS, no `warning:` lines from `core/` or `src/`.
- Core tests: CTest 2/2. `test_core` runs 22 named tests (7 new, `test_r2_06` to `test_r2_12`). The
  acceptance fuzz's reference model now knows `blocked` and the priority table and compares the mode as
  well as the parse: 200,000 lines, 0 mismatches, 4,673 accepted lines with `blocked=1`.
- Bridge tests: 425 passed (new: `tools/tests/test_blocked.py`; `tools/tests/conftest.py` checks every
  line any in-process test builds against the 5-field format).
- Repo root: `python -m unittest discover -s tests -p test_web.py` 11 passed (4 new); the whole root
  suite, 150 tests, passes.
- Planted bugs caught: `ok == False` instead of `ok is False` in the bridge, and the BLOCKED priority row
  removed from `core/`.
- Not run: `--once --dry-run` against the live dashboard. The live install runs `main`, which doesn't
  have the new fields until this is merged; do it as part of B10.

Known limits (non-blocking):

- Magenta can't say which of its causes is active (signed out, unshipped, failed); the dashboard's
  banner and build list can. The count adds unshipped and failed builds together.
- The acknowledge lives only on the board: the dashboard doesn't learn about it, and a board reset
  forgets it. There is no re-nag timer; `QUIET` stays visibly magenta instead.
- A count change can land mid-cycle, so the first group after a change may be cut short; the next full
  group is right.
- The daemon only reships by itself when the GitHub login goes from bad to good
  (`factory/daemon.py:217-219`). A build that is `unshipped` for another reason while the login is fine
  keeps the light magenta until you press ship on its build page.
- That same reship loop also retries older unshipped builds of a branch that has since been rebuilt. The
  light doesn't count those, but the daemon may open a PR for the outdated build; close it by hand.
- Only the newest 20 unshipped builds are counted (the daemon's reship window, `factory/web/app.py:107-113`).
  In a very busy factory an old unshipped build can drop out and magenta can clear without anyone acting;
  check the dashboard's build list for `unshipped` rows if in doubt.
- `--once` without `--dry-run` exits 1 straight away if the port won't open, instead of backing off.
- When a serial write fails, that poll's line is dropped; the next poll after the backoff sends fresh
  status.
- While the dashboard is down, a dropped port is not reopened until there is a line to send.
- An empty key (`S =1`) is rejected; the SPEC doesn't say what to do with it.
- No test sits exactly on the 120 s heartbeat edge (119 s and 121 s are tested).

## Layout

```
core/       logic with no ESP-IDF headers: line accumulator, parser, status-to-colour, counted blinks,
            the acknowledge rules, the ACK line and the button debounce (status.c)
host/       PC tests for core/ (CMake + CTest): test_core.c (one named test per SPEC criterion),
            test_acceptance.c (parser fuzz), test_acceptance_r3.c (model-based ack/blink tests)
src/        ESP-IDF app: main.c (10 ms loop), console_in.c (UART0 input), led.c (onboard RGB LED),
            button.c (BOOT button, raw level; debounce is in core/), board.h (every pin)
tools/      status_bridge.py (PC side) and its pytest tests; tests/fixtures/ holds the mocked
            /api/status, whose keys tests/test_web.py at the repo root locks to the real endpoint
hardware/   WIRING.md: what connects to which pin
```

## Check on the board

None of this has been checked yet: it needs a person with a flashed devkit. Note what you saw, with the
date, in `hardware/WIRING.md`.

- **B1.** The LED is on GPIO48 on DevKitC-1 v1.0; if it stays dark, try GPIO38 (v1.1) in `src/board.h`.
- **B2.** Typing `S running=1` + Enter in `pio device monitor` makes the LED pulse blue and logs
  `ok RUNNING`; `S nonsense` logs `bad line` and leaves the LED alone.
- **B3.** With no input for 30 s the LED goes dim white.
- **B4.** Starting and stopping `status_bridge.py` on the UART port does **not** reset the board (the
  boot banner does not reappear in a second monitor, and the LED does not flash to dim white).
- **B5.** With the factory running, pausing it from the dashboard turns the LED amber within about 2 s.
- **B6.** Stopping the daemon while the dashboard stays up turns the LED to a slow red blink after
  about 2 min.
- **B7.** Colours are distinguishable at a glance (amber vs red especially); if not, tune the constants
  in `core/include/status.h` and update `host/test_core.c` with them.
- **B8.** Typing `S blocked=1` + Enter in `pio device monitor` logs `ok BLOCKED` and the LED blinks
  magenta slowly (2 s on, 2 s off). `S blocked=1 daemon=0` switches to the faster red blink.
- **B9.** Seen one after the other, the magenta blink and the red blink can be told apart at a glance,
  by timing alone if the colour isn't enough. If not, tune `APP_COLOUR_MAGENTA` in `status.h` and its
  tests.
- **B10.** With the bridge running from a merged factory and the GitHub token invalid, the light goes
  magenta within about 2 s (check first with `python tools/status_bridge.py --once --dry-run`, which
  should end `blocked=1`). After `gh auth login` and the daemon's reship it goes back to green or blue
  within about 10 minutes.
- **B11.** Typing `S blocked=1 count=3` + Enter in `pio device monitor` gives 3 short magenta flashes, a
  pause, and repeats; `S blocked=1 count=18` gives 8 short and 1 long. Check from across the room that 1, 5
  and 9+ can be counted at a glance.
- **B12.** Pressing BOOT while it is counting turns the light steady dim magenta, and the monitor shows a
  bare `ACK count=3` line plus `ack taken`. Pressing again logs `press ignored`.
- **B13.** After the acknowledge, `S blocked=1 count=4` makes it blink again; `S blocked=1 count=2` keeps
  it dim.
- **B14.** With the bridge running, a BOOT press shows `status_bridge: board acknowledged count=<n>` in the
  bridge's stderr within one poll (about 2 s).
- **B15.** Holding BOOT and pressing RESET enters download mode (expected). A BOOT press after boot does not
  reset or reflash anything. Dim magenta `(30,0,30)` can be told apart from off and from dim white; if not,
  tune `APP_COLOUR_MAGENTA_DIM` in `core/include/status.h` and its tests.
