# factory-status-light

**Factory status light on an ESP32-S3.** The devkit's onboard RGB LED shows what the factory is doing.
The board stays plugged into the PC over USB. A small Python script, `tools/status_bridge.py`, polls the
factory dashboard (`http://127.0.0.1:8765/api/status`) every 2 s and writes one text line per poll to
the board's serial port; the firmware parses each line and sets the LED. No Wi-Fi, no credentials.

Customer: **internal** · Template: `firmware-esp32` (ESP32-S3, PlatformIO + ESP-IDF)

**Status:** builds and passes the PC tests. Nobody has flashed a board yet, so neither the first
release's colours nor the release 2 magenta "needs you" blink have been seen on real hardware; see
[Check on the board](#check-on-the-board).

## What the colours mean

Checked top to bottom; the first match wins.

| Colour | Meaning | Line that causes it |
|--------|---------|---------------------|
| Dim white `(12,12,12)`, solid | No valid line yet, or none for 30 s (bridge stopped, dashboard down) | (nothing) |
| Red `(150,0,0)`, slow blink (1 s on, 1 s off) | PC is talking but the factory daemon has stopped (heartbeat over 120 s old) | `daemon=0` |
| Magenta `(120,0,120)`, slower blink (2 s on, 2 s off) | **Needs you:** GitHub is signed out, or a finished build is waiting to be shipped | `blocked=1` |
| Red `(150,0,0)`, solid | The last finished build failed | `failed=1` |
| Amber `(120,50,0)`, solid | The factory is paused | `paused=1` |
| Blue `(0,0,255)`, pulsing (2 s triangle, brightness 20 to 255) | An agent is running a task | `running=1` |
| Green `(0,60,0)`, solid | Idle | all zero |

The magenta blink runs at half the speed of the daemon-down red blink, so the two can be told apart by
timing as well as by colour.

### Clearing magenta

Magenta means the factory finished work but can't hand it over without you. The bridge sends
`blocked=1` when the dashboard's stored GitHub login check (kv `github:auth`) says `ok: false`, or when
`/api/status` reports `unshipped` > 0 (the newest build of a branch is `unshipped`, among the newest 20).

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
They do not need the board or a running factory.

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
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1>\n
```

A line is at most 64 characters before `\r\n` (the longest the bridge sends is 48). The bridge always
sends all five fields in this order. Missing keys default to `running=0 paused=0 failed=0 daemon=1
blocked=0`; unknown keys are ignored, so the bridge can add fields later. Mixing versions is safe: firmware
from the first release ignores `blocked`, and this firmware reads an old 4-field line as `blocked=0`. Anything else (wrong first word,
a value other than `0`/`1` for a known key, a token without `=`, an over-long line) is rejected and
changes nothing, not even the 30 s timer. The firmware logs `ok <STATE>` or `bad line` for each line.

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

- Magenta can't say which of its two causes is active; the dashboard's banner and build list can.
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
core/       logic with no ESP-IDF headers: line accumulator, parser, status-to-colour (status.c)
host/       PC tests for core/ (CMake + CTest), one named test per SPEC criterion
src/        ESP-IDF app: main.c (10 ms loop), console_in.c (UART0 input), led.c (onboard RGB LED),
            board.h (every pin)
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
