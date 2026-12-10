# Agent guide: {{project_title}}

MCP server for customer `{{customer}}` on `@modelcontextprotocol/sdk` (v1 API: `McpServer`) with zod schemas.
ESM + strict TypeScript (`module: NodeNext`).

## Commands (run from this directory)

- Install: `npm install` (commit `package-lock.json`)
- Build (typecheck + emit `dist/`): `npm run build`
- Test: `npm test` (Vitest, in-memory client - no subprocess)
- Run: `npm start` (stdio) · Inspect: `npm run inspect`

## How to extend

1. Put the logic in a plain exported function (easy to unit test), like `textStats` in `src/server.ts`.
2. Register it in `createServer()` with `server.registerTool(name, { title, description, inputSchema, outputSchema }, handler)`.
   - `inputSchema`/`outputSchema` are zod *shapes* (objects of zod types), not `z.object(...)`.
   - Return `content` (text for older clients) **and** `structuredContent` matching `outputSchema`.
   - Signal tool-level failures with `{ isError: true, content: [...] }` instead of throwing.
3. Resources: `server.registerResource(...)`; prompts: `server.registerPrompt(...)`.
4. Add tests in `test/` that call the tool through `Client` + `InMemoryTransport.createLinkedPair()`.
5. Split tools into `src/tools/<name>.ts` modules exporting `register(server)` once there are several.

## Rules

- Never write to stdout (`console.log`) in the server - stdout is the protocol channel. Use `console.error`.
- Relative imports need `.js` extensions.
- Read secrets/API keys from `process.env`; document required variables in the README.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
