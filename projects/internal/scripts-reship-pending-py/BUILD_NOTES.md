# Build notes (Shell, 2026-12-27)

- Built to SPEC.md. Demo `greet`/`report` removed; one `reship` subcommand.
- The job text says "20 builds"; the live DB gives 22 planned + 3 superseded = 25 unshipped, as SPEC says.
  Live dry-run confirmed 22 would ship (TESTS.md).
- New files the shipper must commit: `scripts/reship_pending.py`, `src/.../runner.py`, `.gitattributes`
  (`tests/fixtures/*.json -text`, needed for the fixture sha256 test on a CRLF checkout), `tests/conftest.py`,
  `tests/test_core.py`, `TESTS.md`, plus the repo-root workflow `.github/workflows/internal-scripts-reship-pending-py.yml`.
- Nothing outside this project folder was changed. No real `ship` was run against the live DB.
- Tests need `git` >= 2.28 (`git init -b main`).
