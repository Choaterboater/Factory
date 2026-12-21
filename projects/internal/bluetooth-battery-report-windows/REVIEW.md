PASS

# REVIEW: btbattery (re-check after FIXES.md round 1)

Reviewer: Sentinel, 2026-12-21. Checked against SPEC.md and my earlier REVIEW.md (FAIL, one problem).
Only `src/btbattery/cli.py` and `src/btbattery/publisher.py` changed since that review (both 09:09).
`tests/test_sentinel_acceptance.py` is unchanged (09:05, before the fix), so the regression test is still mine.

Note: this shell has `PYTHONIOENCODING=utf-8` set globally. Every check below ran with it and
`PYTHONUTF8` **unset**, because otherwise the bug is masked.

## Earlier findings

1. **Non-ASCII device names crash `list`, `list --json` and `--dry-run` when piped. FIXED.**
   - `cli.py:92`: `list --json` now uses the default `ensure_ascii=True`.
   - `publisher.py:217-218`: `DryRunClient.publish` uses the default `ensure_ascii`. `ha.dumps` is still
     `ensure_ascii=False`, which is correct for the UTF-8 MQTT path.
   - `cli.py:146-147`: `main()` calls `sys.stdout.reconfigure(errors="replace")` before any output.
     `DryRunClient` reads `sys.stdout` when it publishes, so it gets the reconfigured stream.
   - Verified:
     - `ruff check` and `compileall` are clean.
     - `pytest -q -k sentinel_f1` gives 3 passed.
     - The full `pytest -q` gives **140 passed**, exit 0, so AC2 holds.
   - Hand check with a different script than the regression test: a fixture named `Ακουστικά 🎧 耳机`
     (Greek, emoji and CJK).
     - Through `> file`: `list`, `list --json`, `publish --dry-run` and `run --dry-run --once` all exit 0
       with output and nothing on stderr except the INFO log line.
     - Through a pipe: `list --json | json.load` gives back the exact name.
     - Every dry-run discovery/state line parses as JSON and contains the exact name.
     - `list | cat` prints the table with `?` in place of the characters cp1252 can't show, and exits 0.

## Later

- The piped `list` table shows `?` for names outside the console code page. That's acceptable for a
  human-readable view (`--json` keeps the exact name). Writing UTF-8 when stdout isn't a TTY would keep it intact.
- Carried over from the earlier review, all still open and none blocking:
  - `run --poll-s` sets only the AC interval. On battery power, AC18's `--polls 3 --poll-s 1` sleeps 300 s.
    Have it set both intervals, or add `--poll-s-on-battery`.
  - `list` takes about 5.3 s because the paired-AEP query hits its 5 s cap. The devnode `connected` flag has
    never been seen True. Both belong in the real-device check.
  - `republish_all` republishes the last state of devices that have vanished, with a frozen `last_seen`.
  - `Publisher.infos` is trimmed without waiting on the trimmed entries. That only matters if the broker
    stalls for a long time.
  - `via_device: btbattery_{node}` points at a device the agent never announces, as the spec asks. Check
    the HA log on real hardware.
- The project folder is still untracked in git (`?? ./`). The shipping step must commit it.
