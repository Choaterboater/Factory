# factory-status-light

**Factory status light on an ESP32-S3.** The devkit's onboard RGB LED shows what the factory is doing.
The board stays plugged into the PC over USB. A small Python script, `tools/status_bridge.py`, polls the
factory dashboard (`http://127.0.0.1:8765/api/status`) every 2 s and writes one text line per poll to
the board's serial port; the firmware parses each line and sets the LED. No Wi-Fi, no credentials.

Customer: **internal** · Template: `firmware-esp32` (ESP32-S3, PlatformIO + ESP-IDF)

**Status:** builds and passes the PC tests. Nobody has flashed a board yet; see
[Check on the board](#check-on-the-board).

## What the colours mean

Checked top to bottom; the first match wins.

| Colour | Meaning | Line that causes it |
|--------|---------|---------------------|
| Dim white `(12,12,12)`, solid | No valid line yet, or none for 30 s (bridge stopped, dashboard down) | (nothing) |
| Red `(150,0,0)`, slow blink (1 s on, 1 s off) | PC is talking but the factory daemon has stopped (heartbeat over 120 s old) | `daemon=0` |
| Red `(150,0,0)`, solid | The last finished build failed | `failed=1` |
| Amber `(120,50,0)`, solid | The factory is paused | `paused=1` |
| Blue `(0,0,255)`, pulsing (2 s triangle, brightness 20 to 255) | An agent is running a task | `running=1` |
| Green `(0,60,0)`, solid | Idle | all zero |

## Commands

Run from this folder. On this PC, in PowerShell, set `$env:GIT_CEILING_DIRECTORIES="C:/Users/choat"`
before `pio run` (the home folder is an empty git repo and breaks the ESP-IDF build otherwise).

| Task | Command |
|------|---------|
| Install | `pio pkg install` and `python -m pip install -r tools/requirements.txt` |
| Build firmware | `pio run` |
| Core tests (PC) | `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` |
| Bridge tests (PC) | `python -m pytest tools -q` |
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
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1>\n
```

A line is at most 64 characters before `\r\n`. Missing keys default to `running=0 paused=0 failed=0
daemon=1`; unknown keys are ignored, so the bridge can add fields later. Anything else (wrong first word,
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

Known limits (non-blocking):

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
tools/      status_bridge.py (PC side) and its pytest tests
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
