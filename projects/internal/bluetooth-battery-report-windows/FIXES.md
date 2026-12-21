# FIXES: round 1

Fixer: Patch, 2026-12-21. Sources: TESTS.md (FAIL), REVIEW.md (FAIL, problem 1). GATES.md was PASS.
Both reports describe one defect. The `## Later` items in REVIEW.md were left alone on purpose.

## 1. Non-ASCII device names crash `list`, `list --json` and `publish/run --dry-run` when stdout is piped

**Reproduced first:** with `PYTHONUTF8` and `PYTHONIOENCODING` unset, `python -m pytest -q -k sentinel_f1`
gave 3 failed (the emoji/CJK fixture through a pipe, which ends in `UnicodeEncodeError` on cp1252 stdout).

**Root cause:** on Windows, Python encodes a piped or redirected stdout in the ANSI code page (cp1252).
`list --json` and `DryRunClient.publish` wrote JSON with `ensure_ascii=False`, and the table printed
the raw name, so any character outside cp1252 raised an error before any output was written.

**Changes:**
- `src/btbattery/cli.py` `_cmd_list`: `json.dumps(...)` now uses the default `ensure_ascii=True`. The output
  is pure ASCII (`\uXXXX` escapes), and every JSON consumer decodes it to the exact original name.
- `src/btbattery/publisher.py` `DryRunClient.publish`: same change. `ha.dumps` is unchanged, because paho
  sends MQTT payloads as UTF-8, and inside the dry-run line the payload string is escaped by the outer dump.
- `src/btbattery/cli.py` `main()`: calls `sys.stdout.reconfigure(errors="replace")` before writing anything,
  so the human-readable table prints `?` for characters the console code page can't encode, instead of crashing.

**Regression test:** `tests/test_sentinel_acceptance.py::test_sentinel_f1_non_ascii_device_name_piped`
(three parametrized cases, Sentinel's own test, unchanged). TESTS.md already logs it failing on the old code.

**Verified** (without `PYTHONUTF8`/`PYTHONIOENCODING`):
- `python -m ruff check . && python -m compileall -q src` gives `All checks passed!`
- `python -m pytest -q -rs` gives **140 passed**, 0 skipped (AC2 now holds)
- The reviewer's case by hand: a fixture named `Наушники 🎧`, `list > file` exits 0 (name shown as `?`),
  and piping `list --json` into `json.load` gives back the exact name.
