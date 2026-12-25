PASS

# REVIEW: factory-status-light, release 3 (counted blinks + BOOT acknowledge)

Sentinel, 2026-12-25. Checked against SPEC.md (release 3), criteria 1-32. This replaces the release 2
review. It builds and passes the PC tests. Nobody has flashed it to a board, so B11-B15 stay open in the
README.

## What I checked myself

- Core tests (AGENTS.md CTest command): 3/3 pass (`core`, `acceptance`, `acceptance_r3`). No compiler
  warnings in the MSVC build.
- Bridge: `python -m pytest tools -q` gives **523 passed**, more than the 445 required.
- Endpoint, from the repo root: `python -m unittest discover -s tests -p test_web.py` ran **15** tests, OK.
- `grep -rE "esp_|freertos|driver/" core/` prints nothing.
- `git diff de0182f -- tools/tests/test_r2_docs.py` is empty.
- I did not run `pio run` again. TESTS.md records a clean `[SUCCESS]` with 0 `warning:` lines, and
  `src/` has not changed since then.

## Code read against the SPEC

- **Parser** (`core/src/status.c:53-61`): `count` matches `0|[1-9][0-9]?` exactly, and a bad value
  rejects the whole line before `*out` is written. The default is `APP_COUNT_NONE`.
- **Ack rules** (`status.c:91-104`): the feed applies the three rules in SPEC order (blocked=0 clears
  the ack, a rise re-arms, a fall or equal count lowers the mark). A press is accepted only in `BLOCKED`.
  STALE and DAEMON_DOWN never touch the ack, so once those modes end the light comes back `QUIET`.
  Priority rows 1 and 2 are checked before `acked` (`status.c:107-109`).
- **Encoder** (`status.c:160-176`): the timings match the table for 1-8 flashes and for 9 or more
  (8 short flashes, a long one from 4800 to 5700, an 8000 ms cycle). Counts 0 and NONE fall back to
  release 2's 4000 ms blink.
- **Debounce** (`status.c:184-201`): this is the SPEC's own algorithm. The subtraction is wrap-safe, and
  a button held at boot gives no event.
- **Ack line**: `snprintf` truncates safely. `main.c` prints it with `printf` and `fflush`, so the line
  has no ESP_LOG prefix, and it goes out on the same UART0 console as the logs (`sdkconfig.defaults`).
- **Endpoint** (`factory/web/app.py` `failed_builds_count`): it takes the 20 newest `fail`/`error` rows,
  then keeps only those that are the newest build of their branch (the MAX(id) is over all statuses).
  Rows with a null branch count once each. The test suite also checks it against a reference model.
- **Bridge**: `_count_field` rejects bools, floats, strings and values ≤ 0. `count` is capped at 99.
  `blocked` is now `github ok is False or count > 0`. `read_acks` only calls `read(in_waiting)`, checks
  the whole line with `fullmatch`, strips `\r`, drops partial lines over 256 bytes, and closes the port
  on `OSError`. In `run()` it is called after the send succeeds and never in `--dry-run`.
- **Pins/docs**: GPIO0 is in `board.h` and in the WIRING.md row, with the strapping-pin warning.
  `button.c` uses `driver/gpio.h` `gpio_config`, and `esp_driver_gpio` is in `src/CMakeLists.txt`. The
  README has the counting section, the dependency note, the `gh auth login` note and B11-B15.

## For the next step (ship)

- SPEC task 6: the repo-root `factory/web/app.py` and `tests/test_web.py` are still uncommitted
  (`git status --short -- factory tests skills scripts` lists only those two). They must be in the
  branch commit, like dc4f600 last round. Shipping also needs `gh auth login` first (SPEC "Dependency").
  Releases 2 and 3 go out as one PR.

## Later

- `failed_builds_count` makes two separate queries with no transaction around them. If a build is
  inserted between the two, the count can be off by one for one poll. This doesn't matter for a
  2 s status light.
- `read_acks`: while it is discarding an over-long line, bytes still build up in `_rx` until they pass
  256 again. This is harmless (the over-long line is dropped either way), but a plain "skip until the
  next newline" would be easier to follow.
- A count change mid-cycle can cut the flashes short for one cycle. The SPEC accepts this.
- `APP_COLOUR_MAGENTA_DIM (30,0,30)` may be hard to tell apart from off or dim white on the real LED.
  That is B15's job, so retune it after the board check.
