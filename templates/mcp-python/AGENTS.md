# Agent guide: {{project_title}}

MCP server for customer `{{customer}}` built on the official Python SDK **v2** (`mcp>=2.3`).
Package `{{project_module}}`, entry point `{{project_module}}.server:main` (stdio transport).

## Commands (run from this directory)

- Install: `python -m pip install -e ".[dev]"` (use a `.venv`)
- Lint: `python -m ruff check .`
- Test: `python -m pytest -q`
- Run: `{{project_name}}` (stdio) or `python -m {{project_module}}.server`

## SDK v2 notes (do not use v1 examples blindly)

- The server class is `mcp.server.mcpserver.MCPServer` (v1's `FastMCP` was renamed; importing
  `mcp.server.fastmcp` fails on v2).
- Register tools with `@mcp.tool()`; resources with `@mcp.resource("scheme://{param}")`; prompts with `@mcp.prompt()`.
- Return a Pydantic model or typed dict for **structured output**; the schema is generated from the annotation.
- Ask for a `Context` parameter (`from mcp.server.mcpserver import Context`) to log, report progress or read resources.
- Tests use the in-process client: `async with mcp.Client(server) as client: await client.call_tool(...)`.
  Result fields are snake_case (`structured_content`, `is_error`).

## How to extend

1. Write the tool as a plain, typed, documented function (the docstring becomes the tool description).
2. Decorate it with `@mcp.tool()`; keep side effects (HTTP calls, DB) behind small helpers you can monkeypatch.
3. Add a unit test for the function **and** a test that calls it through `Client` in `tests/`.
4. Never print to stdout in stdio mode - it corrupts the protocol. Log to stderr instead.
5. Secrets (API keys) come from environment variables passed by the MCP client config.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
