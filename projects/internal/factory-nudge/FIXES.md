# Fixes: factory-nudge

## Round 1 (Patch, 2026-12-25)

Inputs: GATES.md (PASS), REVIEW.md (FAIL). There was no TESTS.md or SECURITY.md in the folder. The tester failure matches the reviewer's: `ruff check .` (AC1, the CI Lint step) exited 1 on `tests/test_acceptance.py`, a file added after the gate ran.

### REVIEW Must-fix 1: ruff fails on `tests/test_acceptance.py`
- **I001** (unsorted imports): ran `ruff check --fix tests/test_acceptance.py`. That split the line into `from factory_nudge import cli, db, rules, state` and `from factory_nudge import poll as poll_mod`.
- **B007** (unused loop variable `g`): changed `for g, fp in enumerate(FPS):` to `for fp in FPS:` (now line 468). `g` wasn't used anywhere in the loop body, so the loop does the same thing.
- No test was weakened or removed, and no app code changed.

### Verification
- `.venv/Scripts/python.exe -m ruff check .`: `All checks passed!` (exit 0)
- `.venv/Scripts/python.exe -m pytest -q`: 99 passed
- Those are the same commands the CI workflow runs (`.github/workflows/internal-factory-nudge.yml`: pip install, ruff check, pytest).

### Not touched
- I left every item under REVIEW.md `## Later` alone (cp1252 dry-run encoding, dry-run publisher exception, vague mqtt port error, per-message MQTT connection, unconditional state rewrite).
