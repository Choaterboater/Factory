PASS

# Review: factory-nudge, re-check (Sentinel, 2026-12-25)

## Earlier findings

1. **`tests/test_acceptance.py`: ruff failed (AC1, CI Lint step): FIXED.**
   - I001: the imports are now split at lines 25-26 (`from factory_nudge import cli, db, rules, state` / `from factory_nudge import poll as poll_mod`).
   - B007: line 468 now reads `for fp in FPS:`.
   - `.venv/Scripts/python.exe -m ruff check .` prints "All checks passed!" and exits 0.

## Re-verification (fix broke nothing)
- `.venv/Scripts/python.exe -m pytest -q -rs`: 99 passed, 0 skipped. That's the same count as before, so no test was dropped.
- Only `tests/test_acceptance.py` changed in this round. It's the only file modified after the app sources, which matches FIXES.md.
- AC2: `import factory_nudge.cli` still leaves `paho` out of `sys.modules`.
- Live read-only `--once --dry-run --db D:/factory/factory.db` still prints the two AC3 blocks (18 unshipped `0933c83dbdab`, plus `github-auth`) and exits 0.
- The workflow `.github/workflows/internal-factory-nudge.yml` is still present at the worktree root.

Note for the shipper: the project folder and the root workflow are both untracked. Stage `projects/internal/factory-nudge/` (minus the ignored `.venv`, caches and `.hypothesis`) **and** `.github/workflows/internal-factory-nudge.yml`.

## Later
(Carried over from the first review. All are unchanged and none of them fail this check.)
- `cli.py:96-103`: under `--once`, a `UnicodeEncodeError` from `StdoutPublisher` on a cp1252 console gives a traceback (dry-run only). Consider `sys.stdout.reconfigure(errors="replace")`.
- `poll.py:367-373`: dry-run lets a publisher exception escape. That's harmless for StdoutPublisher.
- `config.py:209`: a non-numeric `[mqtt].port` raises a vague `ValueError` message. It is still caught as a config error.
- `MqttPublisher` opens a new connection for each message. That's fine at this volume.
- Each poll rewrites the state file even when nothing changed. That's harmless.
