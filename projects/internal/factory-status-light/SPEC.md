# SPEC: factory-status-light

Atlas, 2026-12-18. Built on the `firmware-esp32` template scaffold already in this folder and on
`RESEARCH.md` (Scout). Findings that shaped a feature are marked **[R1]** to **[R6]**, matching the
numbered recommendations in RESEARCH.md.

## What it does and who it is for

The factory operator (the user) wants to see what the factory is doing without opening the dashboard.
An ESP32-S3-DevKitC-1 stays plugged into the PC over USB (UART port) and its onboard RGB LED shows the
factory's state: **green** when idle, **pulsing blue** while an agent is running a task, **amber** when
the factory is paused, **red** when the last finished build failed, **slow red blink** when the PC is
talking but the factory daemon has stopped, and **dim white** when the PC has sent nothing valid for 30 s.
A small Python script on the PC, `tools/status_bridge.py`, polls the dashboard's
`http://127.0.0.1:8765/api/status` every 2 s and writes one text line per poll to the board's serial
port. The firmware reads lines from the console UART and sets the LED. There is no Wi-Fi and there are
no credentials.

## Language, framework, how it runs

- **Firmware:** C99, PlatformIO + ESP-IDF, board `esp32-s3-devkitc-1` (as scaffolded). Logic in `core/`
  (no ESP-IDF headers), hardware in `src/`. Build with `pio run`. On this PC set
  `$env:GIT_CEILING_DIRECTORIES="C:/Users/choat"` in PowerShell first (the home folder is an empty git
  repo and breaks the ESP-IDF build otherwise).
- **Core tests:** CMake + CTest in `host/` (the template's command, unchanged).
- **Bridge:** Python 3.10+, standard library (`urllib.request`, `json`, `datetime`, `argparse`) plus
  `pyserial`. Run: `python tools/status_bridge.py --port COM5`. Tests: `python -m pytest tools -q`
  with a fake serial port and a fake HTTP fetch; no board and no running factory needed.

## The line protocol (fixed; both sides code against this)

```
S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1>\n
```

1. A line ends at `\n`. A `\r` before it is ignored. Lines longer than **64 characters** (not counting
   `\r\n`) are rejected; the bytes up to the next `\n` are thrown away.
2. A valid line starts with `S` followed by one space, then zero or more space-separated `key=value`
   tokens. Any other line (empty, a different first word, a token without `=`) is rejected.
3. Known keys are `running`, `paused`, `failed`, `daemon`. Their value must be exactly `0` or `1`;
   anything else rejects the whole line.
4. **Unknown keys are ignored** (any value), so the bridge can add fields such as `limited=` later
   without breaking older firmware **[R4]**.
5. Missing known keys take defaults: `running=0 paused=0 failed=0 daemon=1`.
6. A rejected line changes nothing: not the state, not the 30 s timer.

## Priority order (fixed) [R3][R4]

Checked top to bottom; the first match wins. `t` is milliseconds since boot.

| # | Condition | LED (R,G,B) | Name in code |
|---|-----------|-------------|--------------|
| 1 | No valid line yet, or `t - last_valid >= 30000` | dim white `(12,12,12)` solid | `STALE` |
| 2 | `daemon=0` | red `(150,0,0)` for `t % 2000 < 1000`, off `(0,0,0)` otherwise | `DAEMON_DOWN` |
| 3 | `failed=1` | red `(150,0,0)` solid | `FAILED` |
| 4 | `paused=1` | amber `(120,50,0)` solid | `PAUSED` |
| 5 | `running=1` | blue `(0,0,255)` scaled by `pulse(t)` | `RUNNING` |
| 6 | otherwise | green `(0,60,0)` solid | `IDLE` |

`pulse(t)`: a triangle with a 2000 ms period, `x = t % 2000`, `tri = x < 1000 ? x : 2000 - x`,
`level = 20 + 235 * tri / 1000` (integer maths). So `pulse(0)=20`, `pulse(500)=137`, `pulse(1000)=255`,
`pulse(1500)=137`, `pulse(2000)=20`. The blue value is `app_scale((0,0,255), level)` with the template's
existing `app_scale`. All time comparisons use unsigned subtraction so they stay correct when the
32-bit millisecond counter wraps.

## How the bridge derives each field from /api/status

The endpoint is `factory/web/app.py:212`. It returns `paused`, `heartbeat` (ISO 8601 UTC, e.g.
`2026-12-18T10:00:00+00:00`), `agents[]` with `status`, and `board` (task counts per column).

- `running=1` when `board["running"] > 0` **or** any agent has `status == "running"`.
- `paused=1` when `paused` is truthy.
- `failed=1` **only** when the response has `last_finished` and `last_finished["status"] == "failed"`.
  If `last_finished` is missing, send `failed=0`. **Never** use `board["failed"]`: it counts every
  failed or cancelled task in the recent list, so the light would stay red forever **[R2]**. Adding
  `last_finished` to the API is a separate factory task (Bolt), not part of this project.
- `daemon=0` when `heartbeat` is missing, cannot be parsed, or is more than **120 s** older than the PC's
  current UTC time; otherwise `daemon=1` **[R3]**.
- If the HTTP request fails (connection refused, timeout of 1.5 s, non-200, invalid JSON), the bridge
  **sends nothing** for that poll, so the board falls to dim white after 30 s, as the job intends.

## Features

1. **Line reader and parser in `core/`.** A byte-by-byte line accumulator (handles `\r\n`, split
   writes, overlong lines) and a parser that turns a line into a status struct or rejects it, following
   the protocol above. Host-tested.
2. **State-to-colour logic in `core/`.** A small state holder (`last status`, `last valid time`,
   `ever received`) with `app_status_feed(now_ms, status)` and `app_status_colour(now_ms)` that apply the
   priority table and the pulse/blink timing. Time is always passed in. Host-tested as a table.
3. **Firmware wiring in `src/`.** A `console_in.c` driver that installs the ESP-IDF UART driver on the
   console UART (UART0, 115200 baud, the devkit's UART USB port) and returns bytes without blocking.
   `main.c` loops every 10 ms: read bytes, feed the accumulator, on a complete line parse it, feed valid
   ones to the state, log `ok <name>` or `bad line` with `ESP_LOGI`, and set the LED with the existing
   `led_set`. Uses `esp_driver_uart`, not the legacy driver.
4. **`tools/status_bridge.py`.** Polls the URL every `--interval` seconds (default 2), builds the line
   from the response as above, and writes it to the serial port. Opens the port **once**: builds
   `serial.Serial()` with no port, sets `baudrate=115200`, `dtr=False`, `rts=False`, then sets `port`
   and calls `open()`, and keeps it open across polls **[R1]**. On a serial error it closes the port and
   reconnects with backoff 2, 4, 8, 16, 30, 30 … seconds; it never crashes on an unplugged board, a
   missing dashboard or a changed COM port **[R2 pain point]**. Options: `--port` (required, or env
   `STATUS_LIGHT_PORT`), `--url` (default `http://127.0.0.1:8765/api/status`), `--interval`,
   `--once` (one poll, print the line, exit 0; used for manual checks), `--dry-run` (print lines instead
   of opening a port). Ctrl+C exits with code 0 after closing the port.
5. **Bridge tests** in `tools/tests/test_status_bridge.py` using a fake serial class and a fake fetch
   function injected into the bridge (no monkeypatching of `serial` internals needed). The design must
   let tests pass `now`, `fetch`, `serial_factory` and `sleep` in, so no test waits on real time.
6. **Docs.** README: what each colour means, how to run the bridge, which USB port to use (UART, not
   USB) and why (the native USB port resets the chip when the port opens **[R1]**), and the "Check on
   the board" list below. `hardware/WIRING.md` and `src/board.h`: the console UART and its pins.

## Acceptance criteria

Run from `projects/internal/factory-status-light/` on this PC. "Core tests" means the template command
`cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`.
"Bridge tests" means `python -m pytest tools -q`.

**Build and suites**

1. `pio run` (with `GIT_CEILING_DIRECTORIES` set as above) finishes with `SUCCESS` and the build log
   shows no warnings from files under `core/` or `src/`.
2. The core tests pass (exit code 0) and the test output ends with `ok`.
3. The bridge tests pass (exit code 0) and pytest reports at least 12 tests.
4. `core/` includes no ESP-IDF or FreeRTOS headers: `grep -rE "esp_|freertos|driver/" core/` prints nothing.
5. `src/` uses no legacy RMT header (`grep -r "driver/rmt.h" src/` prints nothing) and
   `src/CMakeLists.txt` lists `esp_driver_uart` in `REQUIRES` (`driver/uart.h` from that component is
   the current UART API and is allowed).

**Parser (each a named check in the core tests)**

6. `S running=1 paused=0 failed=0 daemon=1` parses to running=1, paused=0, failed=0, daemon=1.
7. `S running=1` parses with the defaults paused=0, failed=0, daemon=1; `S ` (S and a space only)
   parses to all defaults.
8. `S running=1 limited=1 foo=bar` parses (unknown keys ignored) with running=1.
9. Each of these is rejected: empty line, `X running=1`, `S running=2`, `S running=`, `S running`,
   `s running=1`, `Srunning=1`.
10. The accumulator returns the same line for `"S running=1\n"`, `"S running=1\r\n"`, and the same
    bytes fed in three separate chunks.
11. A 65-character line followed by `\n` and then `S paused=1\n` yields a rejection for the first and
    a valid paused line for the second; a 64-character valid line is accepted.

**State and colour (each a named check in the core tests)**

12. Before any valid line, `app_status_colour(t)` is `(12,12,12)` for t = 0 and t = 100000.
13. After a valid idle line fed at t = 1000: colour at 30999 is green `(0,60,0)`; at 31000 it is dim
    white `(12,12,12)`.
14. A rejected line at t = 20000 does not reset the timer: colour at 31000 is still dim white.
15. A valid idle line fed at `t = 0xFFFFF000` gives green at `t = 0x00000F00` (after wrap-around,
    7936 ms later) and at `t = 0x0000652F` (29999 ms later), and dim white at `t = 0x00006530`
    (exactly 30000 ms later: 4096 before the wrap + 25904 after).
16. Priority conflicts, each fed then read 100 ms later: `daemon=0 failed=1 paused=1 running=1` →
    daemon-down; `failed=1 paused=1 running=1` → red `(150,0,0)`; `paused=1 running=1` → amber
    `(120,50,0)`; `running=1` → blue; all zero → green.
17. Daemon-down blink: red `(150,0,0)` at t%2000 = 0 and 999, off `(0,0,0)` at 1000 and 1999.
18. Running pulse: blue component is 20, 137, 255, 137 at t%2000 = 0, 500, 1000, 1500; red and green
    are 0; the blue value never decreases from 0 to 1000.
19. The template's existing heartbeat and scale tests still pass (or are removed together with
    `app_heartbeat_level` if main.c no longer uses it; `app_scale` stays and keeps its test).

**Bridge (each a named pytest test)**

20. Status `{"paused": false, "heartbeat": <now - 10 s>, "agents": [], "board": {"running": 0, "failed": 7}}`
    produces exactly `S running=0 paused=0 failed=0 daemon=1\n` (proves `board.failed` is ignored).
21. `board.running = 1` gives `running=1`; `board.running = 0` with one agent `status: "running"` also
    gives `running=1`.
22. `last_finished: {"status": "failed"}` gives `failed=1`; `{"status": "done"}` and a missing
    `last_finished` give `failed=0`.
23. Heartbeat 119 s old gives `daemon=1`; 121 s old, missing, `null` and `"garbage"` each give `daemon=0`.
24. A fetch that raises (`URLError`, timeout, bad JSON) writes nothing to the fake port and does not
    raise out of the poll function.
25. Over 5 polls with no errors, the fake serial factory is called once, `open()` is called once, and
    `dtr` and `rts` were both `False` before `open()` was called (the fake records the order).
26. A `write()` that raises `serial.SerialException` makes the bridge close the port; the next
    reconnect attempts wait 2, 4, 8, 16, 30, 30 s (captured from the injected `sleep`), and after the
    fake starts working again the line is written and the backoff resets to 2.
27. Opening a port that does not exist (factory raises `SerialException`) does not crash the loop; it
    is retried with the same backoff.
28. `python tools/status_bridge.py --once --dry-run --url http://127.0.0.1:9/nothing` exits 0 and prints
    nothing to stdout (dashboard unreachable → no line); `--help` exits 0 and lists `--port`, `--url`,
    `--interval`, `--once`, `--dry-run`.
29. Running with no `--port` and no `STATUS_LIGHT_PORT` (and no `--dry-run`) exits with code 2 and an
    error message naming `--port`.

**Docs and pins**

30. `src/board.h` defines the console UART number and its TX/RX pins (UART0, GPIO43/GPIO44), and
    `hardware/WIRING.md` has a row for each, in the same change.
31. README has: a colour table matching the priority table above, the bridge command, the
    "use the UART port" note, and a "Check on the board" section listing every item below.
32. `.factory/project.json` `commands.test` runs both the core tests and the bridge tests, and
    `tools/requirements.txt` pins `pyserial` and `pytest`.

## Check on the board (does not block the build; needs a person and a flashed devkit)

- B1. The LED is on GPIO48 on this devkit (v1.0); if it stays dark, try GPIO38 (v1.1).
- B2. Typing `S running=1` + Enter in `pio device monitor` turns the LED pulsing blue, and the log shows
  `ok RUNNING`; `S nonsense` logs `bad line` and leaves the LED alone.
- B3. With no input for 30 s the LED goes dim white.
- B4. Starting and stopping `status_bridge.py` on the UART port does **not** reset the board (the boot
  banner does not reappear in a second monitor, and the LED does not flash to dim white).
- B5. With the factory running, pausing it from the dashboard turns the LED amber within about 2 s.
- B6. Stopping the daemon while the dashboard stays up turns the LED to slow red blink after about 2 min.
- B7. Colours are distinguishable at a glance (amber vs red especially); tune the constants if not, and
  update the tests with them.

## Out of scope (reviewer: do not ask for these)

- Wi-Fi, Home Assistant, MQTT, any network on the board, and any credentials.
- The native USB (USB-Serial-JTAG) port, and TinyUSB / USB-CDC on the board.
- A rate-limited / waiting colour (RESEARCH [R5]). The parser already ignores unknown keys, so it can
  come later.
- Changing `factory/web/app.py` to add `last_finished`. That is a separate factory task for Bolt; this
  project only reads the field when it is there.
- Auto-detecting the COM port, running the bridge as a Windows service, or a tray icon.
- External LED strips or any pin other than the onboard LED and the console UART.
- Any claim that the light works on hardware. "Builds and passes the PC tests" is the bar.

## Task list for the builder

1. **Volt** — `core/`: add `app_line_t` accumulator, `app_parse_status()`, the status holder and
   `app_status_colour()` with the constants above (new `core/include/status.h` + `core/src/status.c`, or
   in `app_core.*`). Done when criteria 4 and 6–19 pass.
2. **Volt** — `src/`: `console_in.c/.h` on UART0 with `esp_driver_uart`, rewrite the `main.c` loop,
   update `src/CMakeLists.txt`, `board.h`, `WIRING.md`, and `sdkconfig.defaults`
   (`CONFIG_ESP_CONSOLE_UART_DEFAULT=y`, `CONFIG_ESP_CONSOLE_UART_BAUDRATE=115200`). Done when
   criteria 1, 5 and 30 pass.
3. **Shell** — `tools/status_bridge.py`, `tools/requirements.txt`, `tools/tests/test_status_bridge.py`,
   coding against the protocol and bridge rules above (no need to touch C). Done when criteria 3 and
   20–29 pass.
4. **Volt** — README, `.factory/project.json` test command, and the CI workflow
   (`.github/workflows/internal-factory-status-light.yml`: add a pytest step to `host-tests`).
   Done when criteria 2, 31 and 32 pass and every criterion 1–32 has been run once on this PC.
5. **Sentinel** — review against criteria 1–32, one by one, and against "Out of scope".
