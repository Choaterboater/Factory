PASS

# TESTS: factory-status-light

Sentinel, 2026-12-18, round 2. Checked against SPEC.md criteria 1-32 on this PC (Windows 11, MSVC,
PlatformIO, Python 3.14, pyserial 3.5, pytest 9.0.3). No board attached.

**Verdict: PASS.** The firmware builds and passes the PC tests. The bridge (SPEC task 3) that was
missing in round 1 is now delivered and passes every criterion. Nothing here was run on a board. B1-B7
are SKIPPED and listed in the README.

Since round 1, only `tools/` (plus FIXES.md and GATES.md) changed; `core/`, `src/`, `host/` and the docs
are older than the round-1 TESTS.md. I re-ran everything anyway, including a clean firmware build.

## Commands run

| Check | Command | Result |
|-------|---------|--------|
| Firmware build (clean) | `pio run -t clean; pio run` with `GIT_CEILING_DIRECTORIES=C:/Users/choat` | `[SUCCESS]`, exit 0, 0 `warning:` lines in the whole log |
| Core tests | template cmake/ctest command | exit 0, 2/2 ctest tests (`core`, `acceptance`), each ends `ok` |
| Bridge tests | `python -m pytest tools -q` | exit 0, **365 passed** (42 builder + 20 CLI + 303 link) |
| Install gate | GATES.md | PASS (`tools/requirements.txt` installs) |

## Tests I added this round

`tools/tests/test_acceptance_link.py` (303 tests) for criteria 25-27. They use the SPEC's injection API
(`run(..., serial_factory=, sleep=, now=, max_polls=)`) and my own fake port, separate from the builder's fakes:

- `test_c25_one_port_one_open_dtr_rts_low_before_open`: 5 polls, 1 `Serial()`, 1 `open()`.
  `baudrate=115200`, `dtr=False`, `rts=False` and `port` are all set before `open()`, with `port` last.
  The port is closed when the loop ends.
- `test_c26_unplug_closes_port_then_exact_backoff_then_reset`: runs an unplug, six failed reopens,
  a recovery and a second unplug. The waits are exactly `2, 2, 4, 8, 16, 30, 30, 30, 2, 2, 2, 4`. The
  failed port is closed straight after its failed write.
- `test_c27_nonexistent_port_with_real_pyserial_is_retried`: uses no fake. The bridge's default
  factory and real pyserial open `COM250`. It doesn't crash, and the waits are `2, 4, 8, 16, 30, 30, 30`.
- `test_c25_c27_model_fuzz[0-299]`: 300 seeded random scripts of good writes, unplugs and failed opens,
  compared with a reference model of the SPEC backoff rule. The fake checks invariants after every run:
  never two ports open at once, DTR/RTS low before every `open()`, no `Serial` object reopened, nothing left open.

To show these tests can fail, I ran them against five bugs I planted one at a time in a temp copy of
the bridge. The project file was not touched, and the copies are deleted.

| Planted bug | Result |
|-------------|--------|
| DTR/RTS set after `open()` | 301 failed |
| backoff never resets | 151 failed |
| port not closed on error | 232 failed |
| port reopened every poll | 283 failed |
| backoff capped at 16 instead of 30 | 10 failed |

The round-1 files are still in place and pass: `host/test_acceptance.c` (a 200,000-line differential
fuzz of the parser, wrap-around and the pulse/blink) and `tools/tests/test_acceptance_cli.py`
(20 black-box CLI tests).

## Criteria

| # | Criterion | Result |
|---|-----------|--------|
| 1 | `pio run` SUCCESS, no warnings from `core/` or `src/` | PASS (clean build, 0 warnings in total) |
| 2 | Core tests pass, output ends `ok` | PASS |
| 3 | Bridge tests pass, at least 12 tests | PASS (365 passed; the builder's file alone has 42) |
| 4 | No ESP-IDF/FreeRTOS headers in `core/` | PASS (grep prints nothing) |
| 5 | No legacy RMT; `esp_driver_uart` in REQUIRES | PASS |
| 6 | Full line parses | PASS |
| 7 | Defaults; `S ` gives all defaults | PASS |
| 8 | Unknown keys ignored | PASS |
| 9 | Seven rejects | PASS |
| 10 | `\n`, `\r\n` and chunked input give the same line | PASS |
| 11 | 65-char line rejected, then recovers; 64-char line accepted | PASS |
| 12 | Dim white before any line | PASS |
| 13 | Green at 30999, dim white at 31000 | PASS |
| 14 | Rejected line keeps the timer | PASS |
| 15 | Wrap-around at 0xFFFFF000 | PASS |
| 16 | Priority conflicts | PASS |
| 17 | Daemon-down blink | PASS |
| 18 | Running pulse 20/137/255/137, never decreasing | PASS |
| 19 | Template scale test kept (`app_heartbeat_level` removed together with its test) | PASS |
| 20 | `board.failed` ignored, exact line | PASS (`test_c20_*`, builder and CLI) |
| 21 | `running` from board or agent | PASS |
| 22 | `failed` from `last_finished` only | PASS |
| 23 | Heartbeat 119/121 s, missing, null, garbage | PASS |
| 24 | Fetch errors write nothing and don't raise | PASS |
| 25 | Port opened once, DTR/RTS False before `open()` | PASS (builder's tests and mine, with mutation proof) |
| 26 | Backoff 2, 4, 8, 16, 30, 30, then reset | PASS |
| 27 | Missing port retried with backoff | PASS (including with real pyserial on a missing COM port) |
| 28 | `--once --dry-run` to an unreachable URL: exit 0, empty stdout; `--help` lists all 5 options | PASS (checked by hand and by the CLI tests) |
| 29 | No port: exit 2 and an error naming `--port` | PASS (`error: --port is required ...`, exit 2) |
| 30 | `board.h` UART0 GPIO43/44, with WIRING.md rows | PASS |
| 31 | README colour table, bridge command, UART note, Check on the board B1-B7 | PASS |
| 32 | `commands.test` runs both suites; requirements pin pyserial and pytest | PASS (`pyserial==3.5`, `pytest==9.0.3`) |
| B1-B7 | Check on the board | SKIPPED: needs a person with a flashed devkit; listed in the README |
| CI | `host-tests` job runs pytest; workflow green | SKIPPED: needs a pull request; the workflow has the install and pytest steps |

Out of scope: nothing out of scope was added (no Wi-Fi, no native USB, no credentials, no COM-port
auto-detect).

## Failure output

None.

## Non-blocking notes

- A port object whose `open()` failed is dropped without `close()`. That's harmless with pyserial,
  because a failed open leaves nothing open.
- With `--once` and a real port that can't be opened, the bridge exits 1 (FIXES.md says why). The SPEC
  only fixes the dry-run case, which exits 0.
- While the dashboard is down, the bridge doesn't try to reopen a dropped port; it tries on the first
  poll that has a line. That's fine: there is nothing to send until then.
- Still open from round 1: the SPEC doesn't say what to do with an empty key (`S =1`). `core/` rejects it.
