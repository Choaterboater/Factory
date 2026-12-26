# Agent guide: mcp-pack-check-packaging

A **CLI** (not an MCP server) for customer `internal`: `mcp-pack-check PROJECT_DIR` installs a Python MCP server
project into a fresh temp venv and smoke-tests its installed console script over raw JSON-RPC stdio.
Package `mcp_pack_check_packaging`; scripts `mcp-pack-check` and `mcp-pack-check-packaging` -> `mcp_pack_check_packaging.cli:main`.
Runtime dependency: `jsonschema` only (no `mcp` SDK; the probe speaks JSON-RPC itself).

## Commands (run from this directory, in a `.venv`)

- Install: `python -m pip install -e ".[dev]"`
- Lint: `python -m ruff check .` (run `--fix` first; isort flags `from conftest import ...` ordering)
- Test: `python -m pytest -q` (tests marked `slow` pip-install notes-mcp and the fixtures; they need PyPI access)
- Fast tests only: `python -m pytest -q -m "not slow"`
- Run: `mcp-pack-check ../notes-mcp`

## Rules for changes

1. The table goes to **stdout** (it is a CLI). Usage errors go to stderr with exit 2 and no table.
2. Keep the row format and order stable: tests and other workflows parse `^(PASS|FAIL|WARN|SKIP)  (\S+)\s+(.*)$`.
   Extra detail lines must be indented 6 spaces.
3. Never block on a pipe read on the main thread: stdout/stderr are drained by reader threads (Windows can't `select`).
   Every wait has a timeout, and the server process is always killed before `probe()` returns.
4. Never fall back to PATH when looking for the installed script: that would hide the bug this tool catches.
5. The server gets `checks.minimal_env()` only; don't pass the parent environment through.
6. New probe behaviour gets a mode in `tests/fakes/fake_server.py` and a fast test in `tests/test_probe.py`.
   Fixtures under `tests/fixtures/` must stay stdlib-only so installs stay fast.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
