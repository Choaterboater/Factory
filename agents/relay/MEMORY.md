# Relay memory

## Pinned

## Lessons
- 2026-12-09: The local SDK source (`.venv/Lib/site-packages/mcp/server/mcpserver/exceptions.py`, `resources/templates.py`) answers v2 questions faster than examples do: `ToolError` produces `is_error=True`, `ResourceError` produces a protocol error, and `ResourceSecurity` already rejects `..` and absolute paths
- 2026-12-09: Raw stdio smoke tests have to keep stdin open after the last request (`( printf ...; sleep 3 ) | server`), or the server exits before it answers.
- 2026-12-09: Run `ruff check --fix` before the first lint run. The isort rule (I001) flags `from conftest import ...` and imports reordered by `sed`.
