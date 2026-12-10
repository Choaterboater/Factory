# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `mcp-ts` (Model Context Protocol server, official TypeScript SDK)

## Quick start

```sh
npm install
npm test
npm run build
npm start             # runs the server on stdio
npm run inspect       # MCP Inspector UI against the built server
```

## Tools

| Tool | Input | Output |
|------|-------|--------|
| `text_stats` | `{ text: string }` | `{ characters, words, lines }` |

## Use it from an MCP client

Claude Desktop / Claude Code (`.mcp.json`), VS Code / Copilot (`.vscode/mcp.json`) and Codex all take a stdio command:

```json
{
  "mcpServers": {
    "{{project_name}}": {
      "command": "node",
      "args": ["/absolute/path/to/{{project_name}}/dist/index.js"]
    }
  }
}
```
