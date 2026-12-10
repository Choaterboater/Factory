---
name: mcp-server
description: Create an MCP server with the official TypeScript or Python SDK and test it.
tags: [mcp, model context protocol, typescript, python]
---

1. Python: `mcp` package, FastMCP, `@mcp.tool()` functions with type hints and docstrings.
   TypeScript: `@modelcontextprotocol/sdk`, `server.tool(name, zodSchema, handler)`.
2. stdio transport by default; add a .mcp.json snippet for clients.
3. Test with the MCP inspector (`npx @modelcontextprotocol/inspector`) and unit tests per tool.
