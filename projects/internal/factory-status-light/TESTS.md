PASS

# TESTS: factory-status-light

## Release 3 (counted blinks + BOOT acknowledge): Sentinel, 2026-12-25

Checked against SPEC.md (release 3) criteria 1-32 on this PC (Windows 11, MSVC, PlatformIO 6.2 with
ESP-IDF 6.1.1, Python 3.14, pytest 9.0.3). No board attached. **Verdict: PASS.** It builds and passes the
PC tests. Nobody has seen counted blinks or pressed BOOT on a board: B11-B15 stay open in the README.

### Suites (run by me, not copied from GATES.md)

| Check | Command | Result |
|-------|---------|--------|
| Firmware, clean build | `pio run -t clean; pio run` (`GIT_CEILING_DIRECTORIES=C:/Users/choat`) | `[SUCCESS]`, exit 0, **0** `warning:` lines in the whole log. RAM 4.9 %, flash 2.7 % |
| Core tests | AGENTS.md CTest command | **3/3** pass: `core`, `acceptance`, and my new `acceptance_r3`. No MSVC `/W4` warnings |
| Bridge tests | `python -m pytest tools -q` | **523 passed** (builder's 493 + my 30) |
| Endpoint | repo root: `python -m unittest discover -s tests -p test_web.py` | **15** tests, OK |
| Live DB, read-only | `failed_builds_count` / `unshipped_count` on `file:D:/factory/factory.db?mode=ro` | `failed_builds` **0**, `unshipped` **18**; my reference from the SPEC rule also gives 0 |

### What I added (my acceptance tests)

- `host/test_acceptance_r3.c` (+ 5 lines in `host/CMakeLists.txt`, CTest name `acceptance_r3`).
  Model-based testing: 4,000 random runs of 120 actions (status line, count nudge up or down, BOOT press,
  short wait, wait around the 30 s stale edge; a quarter of the runs cross the 32-bit wrap). After every
  step it compares the mode, and the colour at random points over the next 10 s, with a reference written
  only from the SPEC tables and ack rules. Last run: 480,000 steps, 32,629 acks, 115,572 `QUIET` checks,
  13,262 re-arms on a rise, **0 mismatches**. It also checks the encoder against the table for every count
  0..99 and `APP_COUNT_NONE`, at every phase (edges, flash count, lit time, ≥ 2 s dark pause), checks
  `app_ack_format` for every count and buffer sizes 1-20 (no write past `size`), and runs 2,000 random
  bouncy button traces plus exact-timing checks at 10 ms and 1 ms sampling.
- `tools/tests/test_acceptance_r3.py` (30 tests): criterion 27 through the **real command**
  (`--once --dry-run` subprocess against a fake dashboard, 23 payloads) plus 3,000 random payloads against
  the rule; criterion 29 as a fuzz (1,500 random board outputs with near-miss lines, CRLF/LF, cut into
  random chunks) against a reference; reopen after `OSError` does not glue the old half line to new bytes;
  criterion 30 with a strict fake serial that fails if `read(n)` is ever called with `n > in_waiting`.
- **Mutation check** (temp copies, app code untouched). Core, 7 planted bugs, all caught by
  `acceptance_r3`: falling count re-arms, mark not lowered, press accepted in `QUIET`, `daemon=0` clears the
  ack, long flash 800 ms, `APP_COUNT_NONE` stored as the mark, debounce at 29 ms. The last one needed the
  1 ms-sampling check: at 10 ms sampling, 29 and 30 ms act the same. Bridge, 7 planted bugs, all caught:
  `search` instead of `fullmatch`, no `\r` strip, `close()` keeps the half line, `read(4096)`, bools
  counted, no 99 cap, ack read before the write.

### Criteria

| # | Criterion | Result | Evidence |
|---|-----------|--------|----------|
| 1 | `pio run` SUCCESS, no `warning:` from core/ or src/ | PASS | clean build, 0 `warning:` lines in total |
| 2 | Core tests pass, a `pass` line for each `test_r3_NN` (7-21) | PASS | 3/3; `test_core` prints all 15 `pass test_r3_07` … `test_r3_21` |
| 3 | Bridge ≥ 445 tests, no test function deleted, exact lines only gain ` count=<n>` | PASS | 493 before my file, 523 with it. Compared `def test_` names at HEAD and now in every `tools/tests/*.py`: none missing. Note: in `test_blocked.py` one parametrize case (`unshipped: 0.5`) moved from "blocked" to "not blocked". This is required by the SPEC's new int-only rule, and the function stays |
| 4 | test_web.py ≥ 14 tests | PASS | 15 run, OK |
| 5 | `grep -rE "esp_\|freertos\|driver/" core/` empty | PASS | no output |
| 6 | `test_r2_docs.py` passes, unmodified since de0182f | PASS | `git diff de0182f -- tools/tests/test_r2_docs.py` empty; passes in the suite |
| 7 | parse `count=18/0/99/9` | PASS | `test_r3_07`; the `acceptance` fuzz (8,062 accepted lines with a count, 0 mismatches) |
| 8 | no count → `APP_COUNT_NONE`, old defaults | PASS | `test_r3_08`; fuzz reference default |
| 9 | bad counts rejected, `*out` untouched | PASS | `test_r3_09`; fuzz generator emits `07`, `100`, `-1`, `count=`, `count`, `1.0` |
| 10 | 57-char line accepted | PASS | `test_r3_10` |
| 11 | `app_blink_cycle_ms` values | PASS | `test_r3_11`; `acceptance_r3` checks every count |
| 12 | blink edges, flash counts, lit time | PASS | `test_r3_12`; `acceptance_r3` table check, all phases |
| 13 | colour through `app_status_colour`, count 3 and the release 2 rule | PASS | `test_r3_13`; model sequences check the colour at random times |
| 14 | priority, `QUIET` name, 8 distinct names | PASS | `test_r3_14`; model |
| 15 | press acks, `(30,0,30)`, second press ignored | PASS | `test_r3_15`; model (32,629 acks) |
| 16 | press ignored in IDLE/RUNNING/STALE/DAEMON_DOWN | PASS | `test_r3_16`; model |
| 17 | re-arm on rise, incl. 19 → 99 | PASS | `test_r3_17`; model (13,262 re-arms); mutation `falling_rearms` caught |
| 18 | falling count stays quiet and lowers the mark | PASS | `test_r3_18`; mutation `no_lower_mark` caught |
| 19 | `blocked=0` clears; STALE and DAEMON_DOWN keep the ack | PASS | `test_r3_19`; mutation `daemon_clears_ack` caught |
| 20 | `app_ack_format` | PASS | `test_r3_20`; `acceptance_r3` all counts × sizes 1-20 |
| 21 | debounce | PASS | `test_r3_21`; `acceptance_r3` random traces + 1 ms exactness, wrap |
| 22 | acceptance fuzz knows `count`, 0 mismatches, > 1,000 with a count | PASS | `fuzz: 43828 accepted, 156172 rejected, 0 mismatches; … 8062 accepted with a count` |
| 23 | `failed_builds` 0 / 3 / 2 | PASS | `test_api_status_failed_builds_count` |
| 24 | window of 20 | PASS | `test_api_status_failed_builds_window_is_newest_20` |
| 25 | 300 random histories vs. reference | PASS | `test_api_status_failed_builds_matches_spec_reference_model`. I read its reference: it is written from the rule (any later build on the branch supersedes), not from the SQL. Live DB cross-check agrees (0) |
| 26 | fixture key, shape test, int | PASS | fixture has `"failed_builds": 1`; shape test asserts `isinstance(..., int)` |
| 27 | `build_line` count / blocked | PASS | builder's `test_count_ack.py`; my real-command subprocess tests and 3,000 random payloads |
| 28 | conftest six-field check | PASS | `LINE_RE` is exactly the SPEC regex, ≤ 64 chars, autouse wrapper |
| 29 | `read_acks` | PASS | builder's tests for the exact byte cases; my chunked fuzz, over-long, `OSError` |
| 30 | `run()` logs the ack, never blocks, dry-run never reads | PASS | strict fake serial; ack in the same poll after the write; dry-run opens no port |
| 31 | README docs | PASS | 7 colour rows; row 3 has counted blinks and `QUIET (30,0,30)`; `### Counting the magenta blinks` has every point required (one per build, long 9th = 9+, `gh auth login`, BOOT, rise re-arms, press only after the light is on / download mode); six-field protocol line; "Releases 2 and 3 ship together" note; Status says builds and passes the PC tests, not seen on a board |
| 32 | `BOARD_BOOT_BUTTON_GPIO 0`, WIRING row, B11-B15 | PASS | `src/board.h`, `hardware/WIRING.md` GPIO 0 row, README B11-B15 |
| B11-B15 | on the board | SKIPPED | no board attached; they stay in the README's "Check on the board" list |

### Review notes (no failures)

- `src/button.c` uses `driver/gpio.h` `gpio_config` (pull-up, no interrupt), `esp_driver_gpio` is in
  `src/CMakeLists.txt`, and `main.c` prints the ack with `printf` + `fflush` (no log prefix), as the SPEC
  says. I could not check on this PC that `printf` and the UART driver used for `console_in` share UART0
  cleanly; that is what B12/B14 check.
- The live DB now has `unshipped` 18 (the SPEC said 19 while planning); the light would show 9+.

### For the shipper

**Nothing from release 2 or 3 is committed yet.** The whole build is uncommitted on
`factory/internal-factory-status-light`. Stage all of it, including the files outside this folder:
- repo root: `factory/web/app.py`, `tests/test_web.py` (the only changes under `factory`/`tests`, as
  SPEC task 6 requires);
- untracked: `src/button.c`, `src/button.h`, `tools/tests/test_count_ack.py`, and my
  `host/test_acceptance_r3.c`, `tools/tests/test_acceptance_r3.py` (plus the edited `host/CMakeLists.txt`).

Shipping also needs `gh auth login` first. Without it the PR fails with HTTP 401 again, as #17 did.


## Release 2 (`blocked=1`): Sentinel, 2026-12-19

Checked against SPEC.md criteria 1-27 on this PC (Windows 11, MSVC, PlatformIO with ESP-IDF 6.1.1,
Python 3.14, pytest 9.0.3). No board attached. **Verdict: PASS.** It builds and passes the PC tests.
Nobody has seen magenta on a board; B8-B10 stay open in the README.

### Suites

| Check | Command | Result |
|-------|---------|--------|
| Firmware, clean build | `pio run -t clean; pio run` (`GIT_CEILING_DIRECTORIES=C:/Users/choat`) | `[SUCCESS]`, exit 0, **0** `warning:` lines in the whole log |
| Core tests | AGENTS.md CTest command (fresh `host/build`) | 2/2 pass; `test_core` 22 named tests; fuzz 200,000 lines (45,212 accepted, 154,788 rejected), **0 mismatches**, 4,673 accepted with `blocked=1`, 4,015 in BLOCKED mode |
| Bridge tests | `python -m pytest tools -q` | **430 passed** (425 from the builder + 5 new in `test_r2_docs.py`) |
| Endpoint | repo root: `python -m unittest discover -s tests -p test_web.py` | **12 passed** (7 before; 4 from the builder, 1 new from Sentinel) |
| Repo root suite (system Python) | repo root: `python -m unittest discover -s tests` | 151 passed, 1 skipped |

### Criteria

| # | Criterion | Result | Evidence |
|---|-----------|--------|----------|
| 1 | `pio run` SUCCESS, no `core/`/`src/` warnings | PASS | clean build above |
| 2 | Core tests pass | PASS | CTest 2/2 |
| 3 | Bridge tests pass, ≥380 | PASS | 430 |
| 4 | `test_web.py` passes, ≥8 | PASS | 12 |
| 5 | No ESP/FreeRTOS/driver in `core/` | PASS | `grep -rE "esp_\|freertos\|driver/" core/` prints nothing (exit 1) |
| 6 | Parse `blocked=1` / `blocked=0` | PASS | `test_r2_06_parse_blocked` |
| 7 | Missing `blocked` → 0, other defaults hold | PASS | `test_r2_07_blocked_defaults_to_0` (also the old 4-field line) |
| 8 | Bad `blocked` values rejected, `*out` untouched | PASS | `test_r2_08_blocked_bad_values_rejected` (all 5 SPEC strings + one) |
| 9 | Unknown keys still ignored, blocked=0 | PASS | `test_r2_09_unknown_keys_still_ignored` |
| 10 | Priority cases at t=1000/1100, STALE at 31000 | PASS | `test_r2_10_blocked_priority` (all 5 cases) |
| 11 | Blink at 40000…43999 and at 0xFFFFFFFF | PASS | `test_r2_11_blocked_blink` (+ 2000/4000 ms sweep) |
| 12 | `"BLOCKED"`, 7 distinct names | PASS | `test_r2_12_mode_names_distinct` |
| 13 | Release-1 tests 12-18 unchanged values | PASS | still run in `test_core`; diff only widens struct initialisers to 5 fields |
| 14 | Fuzz model + generator know `blocked`, ≥200k lines, 0 mismatches | PASS | `ref_line`/`ref_mode`, `PIECES`/`KEYS` include `blocked`; output above; fuzz now also compares the mode |
| 15 | Fixture shape and exact blocked line | PASS | `test_r2_c15_*` |
| 16 | Each half alone → blocked=1 | PASS | `test_r2_c16_*` (5 cases) |
| 17 | Every listed non-blocking value → blocked=0 | PASS | `test_r2_c17_not_blocked` (all 13 SPEC cases + 2) |
| 18 | Idle payload 5-field line; no exact-line assertion deleted | PASS | `test_r2_c18_*`; test-function counts unchanged in all three files (25, 12, 4); the 5 removed lines in `git diff` are each replaced by their 5-field version |
| 19 | Every built line ≤64, ends `blocked=[01]\n`, keys in order | PASS | `conftest.py` autouse wrapper on every `build_line` call + `assert_protocol_line` on CLI stdout; all 32 combinations; longest line is 48 |
| 20 | CLI `--once --dry-run` vs fake server serving fixture | PASS | `test_r2_c20_cli_once_dry_run_prints_blocked_line` |
| 21 | `github` copied from kv, no `detail`; missing → nulls | PASS | `test_api_status_github_auth` |
| 22 | `unshipped` counting = 3 on the SPEC sequence; 0 when empty | PASS | `test_api_status_unshipped_count`; plus Sentinel's `test_api_status_unshipped_matches_spec_reference_model` (300 random histories vs. a model written from the SPEC text) |
| 23 | Shape lock: endpoint keys = fixture keys | PASS | `test_api_status_shape_matches_status_light_fixture` |
| 24 | README colour table row 3 + 5-field protocol + default | PASS | `test_r2_c24_*` (Sentinel) |
| 25 | "Clearing magenta" note | PASS | `test_r2_c25_clearing_magenta_note` (Sentinel) |
| 26 | `failed=1` gap and "not seen on a board" stated | PASS | `test_r2_c26_*` (Sentinel) |
| 27 | `commands.test` unchanged; README endpoint row | PASS | `test_r2_c27_*` (Sentinel) compares to commit 4856383; `git diff HEAD -- .factory/` is empty |
| B8-B10 | On-board checks | SKIPPED | need a flashed devkit and a person; listed in the README |

### Extra checks (not in the SPEC's list)

- **Live data, read-only.** On a temp copy of `D:\factory\factory.db`: `unshipped_count` = **8** (9 unshipped rows,
  #14 replaced by #16 on `factory/internal-spam-filter-into-scanner`), and `github_auth` = `{"ok": false,
  "checked": "2026-12-19T14:30:56+00:00"}`. Both match the SPEC, so after merging, the bridge would send `blocked=1` today.
- **Planted bugs** (each file backed up with `cp` and restored; restored files compared byte-for-byte):

  | Mutation | Caught by |
  |----------|-----------|
  | endpoint: null-branch rows not counted | 2 web tests fail |
  | endpoint: window `limit=20` → 50 | 1 web test fails |
  | endpoint: "newest per branch" looks only at unshipped rows | 2 web tests fail |
  | endpoint: leaks `detail` | 2 web tests fail |
  | bridge: `bool(unshipped)` instead of `_is_positive_number` | 1 pytest fails |
  | bridge: `not ok` (treats null as signed out) | 1 pytest fails |
  | core: blink on-half one ms too long | `core` fails |
  | core: parser key `"blocke"` | `core` and `acceptance` fail |
  | endpoint: `== id` → `<= id` | not caught; **equivalent** (`latest` is `MAX(id)`, so the two always agree) |

### Notes for review (not failures)

- `unshipped_count` builds its `latest` map over every build, not only the 20-row window. That is
  what the SPEC says ("no build with a higher `id`"), and the reference-model test agrees.
- `failed=1` still can't fire on live data (no `last_finished` in `/api/status`). The README says so
  and the SPEC puts the fix out of scope.

## Release 1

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
