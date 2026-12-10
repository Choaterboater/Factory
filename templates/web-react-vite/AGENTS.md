# Agent guide: {{project_title}}

Full-stack TypeScript web app for customer `{{customer}}`: React 19 + Vite client (`src/`), Hono API (`server/`), Vitest tests (`test/`).

## Commands (run from this directory)

- Install: `npm install` (commit `package-lock.json`)
- Dev: `npm run dev` (API :8787 + Vite :5173 with `/api` proxy)
- Build: `npm run build` (typecheck everything, then `dist/` + `dist-server/`)
- Test: `npm test`
- Prod: `npm start` after build

## How to extend

- **New API route:** add it in `createApp()` in `server/app.ts` under `/api/...`; keep logic in pure functions next to it. Test with `app.request(...)` in a `// @vitest-environment node` test file.
- **Validation:** for request bodies add `zod` + `@hono/zod-validator`.
- **New client call:** add a typed function to `src/api.ts` (always relative `/api/...` URLs so the dev proxy and prod server both work).
- **New UI:** components in `src/components/`; test with Testing Library queries by role/label, stub `fetch` with `vi.stubGlobal`.
- **Routing:** add `react-router` when there is more than one page; the server already falls back to `index.html`.
- **Persistence:** keep data access in `server/` behind a small module so tests can swap it.

## Rules

- `server/` is compiled with `module: NodeNext`: relative imports there need `.js` extensions.
- Do not import `server/` code from `src/` (it would be bundled into the browser) - share types via a `shared/` folder if needed.
- Secrets only via environment variables on the server; never `VITE_*` for secrets (those are public).

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
