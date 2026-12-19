# FIXES: factory-status-light

Patch, 2026-12-18, round 1. Fixes for GATES.md (install), TESTS.md (criteria 3, 20-29, 32) and REVIEW.md
problems 1-3. All three had one cause: SPEC task 3 (the PC half) was never delivered. I wrote it. No
firmware, `core/` or `host/` file changed, and REVIEW's `## Later` items are left alone.

## What I checked

- Install gate: `pio pkg install && python -m pip install -r tools/requirements.txt` gives exit 0.
- Core tests (template cmake/ctest command): 2/2 pass.
- Bridge tests: `python -m pytest tools -q` gives **62 passed**, exit 0. That's Sentinel's 20 black-box
  tests in `test_acceptance_cli.py` (unchanged) plus 42 new ones in `test_status_bridge.py`.
- I planted three bugs in the bridge, one at a time, and the new tests caught each one, then I put the
  correct code back:
  - using `board.failed`: 4 tests fail
  - setting DTR/RTS after `open()`: 1 test fails
  - never resetting the backoff: 1 test fails
- Only PC tests were run: no board was attached and nothing here was flashed.

## Problem 1 / GATES / TESTS 20-29: `tools/status_bridge.py` missing

Added `tools/status_bridge.py`, following SPEC feature 4 and "How the bridge derives each field":
- `build_line(status, now)`:
  - `running` comes from `board.running > 0` (a real number, not a bool or string) or any agent with
    `status == "running"`.
  - `paused` is true when the `paused` field is truthy.
  - `failed` comes only from `last_finished.status == "failed"`; `board.failed` is never read.
  - `daemon=0` when the heartbeat is missing, not a string, can't be parsed, or is more than 120 s old.
    A trailing `Z` is accepted on Python 3.10, and a heartbeat without a timezone is read as UTC.
  - A response that isn't a JSON object gives no line.
- `fetch_status(url)` uses a 1.5 s timeout and raises on any status other than 200. `poll_once`
  catches `OSError`, `ValueError` and `HTTPException` (connection refused, timeout, `HTTPError`, bad
  JSON, truncated body) and returns `None`, so nothing is sent for that poll.
- `SerialLink` builds `serial.Serial()` with no port, sets `baudrate=115200`, `dtr=False` and
  `rts=False`, then sets `port`, calls `open()`, and keeps the port open across polls. On a serial
  error it closes the port, and the loop waits 2, 4, 8, 16, 30, 30… s (instead of the poll interval)
  before the next attempt. A successful write resets the backoff to 2.
- `run(...)` takes `fetch`, `serial_factory`, `sleep` and `now` as arguments, plus `max_polls` for
  tests. The CLI has:
  - `--port` (or env `STATUS_LIGHT_PORT`); if neither is given and there's no `--dry-run`, it exits 2
    with a message naming `--port`.
  - `--url`, `--interval` (must be > 0), `--once` and `--dry-run`.
  - Ctrl+C closes the port and exits 0.
- `import serial` happens only when a real port is opened. Sentinel's tests run the bridge with
  `python -I`, which hides the user-site pyserial on this PC, and `--help`/`--dry-run` shouldn't need
  pyserial anyway.
- A choice the SPEC leaves open: with `--once` and no `--dry-run`, the bridge prints the line and
  writes it to the port. If the port can't be opened it exits 1 at once, with no backoff. That is a
  manual check and should report the failure.

## Problem 2 / TESTS 3, 25-27: `tools/tests/test_status_bridge.py` missing

Added 42 named pytest tests with no real I/O and no real waiting:
- `FakeSerial` records every attribute set, `open()`, `write()` and `close()` in one ordered event list.
  `FakeSerialFactory` takes a per-port plan: `"ok"`, `"open_fails"`, or `n`, meaning n good writes and
  then an unplug.
- They inject a fixed clock, a recording `sleep` and a fake fetch.
- Coverage:
  - Criteria 20-24: the exact line, `board.failed` ignored, running/failed/daemon edge cases including
    119/120/121 s, and fetch errors writing nothing.
  - Criterion 25: one factory call and one `open()` over 5 polls, with DTR/RTS low before `open()`.
  - Criterion 26: the exact sleep sequence 2, 2 / 2, 4, 8, 16, 30, 30 / 2 / 2 / 2, 2 over an unplug,
    five failed reopens, a recovery and a second unplug (the backoff restarts at 2), and the failed
    port closed straight after its failed write.
  - Criterion 27: a missing port retried with the backoff.
  - The `--once` and Ctrl+C paths, and validation of `--interval`.

## Problem 3 / TESTS 32: `tools/requirements.txt` missing

Added `tools/requirements.txt` with `pyserial==3.5` and `pytest==9.0.3`, the versions Sentinel tested
with (pytest 9 needs Python 3.10 or later, and CI uses 3.12). `.factory/project.json` and the CI
workflow already pointed at this file, so they needed no change.
