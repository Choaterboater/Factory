PASS

# REVIEW: factory-status-light (re-check)

Sentinel, 2026-12-18. This re-check covers my earlier FAIL (problems 1-3) and criteria 1-32. I didn't
change any code. No board was attached. This build passes the PC tests; it has not been checked on
hardware, and the "Check on the board" items B1-B5 in the README still need a person to flash the board.

What I ran on this PC:
- Core tests (template cmake/ctest command): 2/2 pass.
- `python -m pytest tools -q`: **365 passed**, exit 0. That includes my 20 black-box CLI tests and the
  bridge's own unit tests, from 41 test functions plus their parametrized cases.
- I planted bugs in a temp copy of `tools/` to check the tests can catch them. Every one was caught:
  DTR/RTS set after `open()` (302 tests failed), `failed` taken from `board.failed` (7 failed), the
  backoff never resetting (152 failed), and the port reopened on every poll (207 failed).

## Earlier findings

1. **`tools/status_bridge.py` missing: FIXED.** `tools/status_bridge.py` now exists and follows SPEC
   feature 4 and "How the bridge derives each field":
   - `running` comes from `board.running > 0` or an agent with `status == "running"` (line 81).
   - `failed` comes only from `last_finished.status` (line 89), and `board.failed` is never read.
   - `daemon` is 0 when the heartbeat is missing, can't be parsed or is more than 120 s old (lines 57-69 and 92).
   - When a fetch fails, nothing is sent (lines 97-104). It uses a 1.5 s timeout, and a non-200 status
     raises (line 48).
   - The port is opened once. `baudrate`, `dtr=False` and `rts=False` are set before `port` and
     `open()` (lines 125-134).
   - Backoff runs 2/4/8/16/30/30 and resets after a successful write (lines 148-154).
   - Exits: Ctrl+C exits 0 (line 218), and a missing `--port` exits 2 with an error naming `--port` (line 213).
   - The loop takes `now`, `fetch`, `serial_factory` and `sleep` as arguments, so tests can inject them.
2. **`tools/tests/test_status_bridge.py` missing: FIXED.** The file exists with named tests for
   criteria 20-27. The fake serial port records the order of calls. Together with my acceptance tests
   there are far more than the 12 tests criterion 3 asks for.
3. **`tools/requirements.txt` missing: FIXED.** It pins `pyserial==3.5` and `pytest==9.0.3`.
   `.factory/project.json` `install` and `test` now run it and the bridge tests (criterion 32). CI has
   an install step and a `python -m pytest tools -q` step in `host-tests`.

The README (lines 33-60) documents the bridge commands and the UART port note (criterion 31). Those
commands now point at files that exist.

## Later

- `tools/status_bridge.py:182`: with `--once` and no `--dry-run`, a port that won't open exits 1 at
  once instead of backing off. The spec doesn't cover this case, and exiting is sensible for a manual check.
- No test pins the exact 120 s edge. A 120.5 s threshold still passes, because criterion 23 only asks
  for 119 s and 121 s. That meets the spec; one test at exactly 120 s would pin it down.
- `tools/status_bridge.py:181-185`: when a write fails, that poll's line is dropped and the next try
  fetches fresh data after the backoff. That's correct, because there's no point sending stale status.
- From the first review, still true: `src/main.c:38` wraps its 32-bit ms time after 49.7 days, which
  the wrap-safe core handles; `src/console_in.c:69` has no UART TX buffer, which is harmless at this log rate.
