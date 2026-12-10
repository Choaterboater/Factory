# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `mcp-python` (Model Context Protocol server, official Python SDK)

## Quick start

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m pytest -q
{{project_name}}          # starts the server on stdio
```

## Tools

| Tool | Input | Output |
|------|-------|--------|
| `text_stats` | `text: str` | `{characters, words, lines}` |

## Use it from an MCP client

Claude Desktop / Claude Code (`.mcp.json`), VS Code / Copilot (`.vscode/mcp.json`) and Codex all accept a
stdio command. Point them at the venv's script, e.g.:

```json
{
  "mcpServers": {
    "{{project_name}}": {
      "command": "/absolute/path/to/.venv/bin/{{project_name}}"
    }
  }
}
```

Debug interactively with the MCP Inspector: `npx @modelcontextprotocol/inspector .venv/bin/{{project_name}}`.
