# Agent guide: {{project_title}}

Fastify 5 REST API in strict TypeScript, ESM (`"type": "module"`, `module: NodeNext`) for customer `{{customer}}`.

## Commands (run from this directory)

- Install: `npm install` (commit the generated `package-lock.json`; CI then uses `npm ci`)
- Build (typecheck src + tests, emit `dist/`): `npm run build`
- Test: `npm test` (Vitest)
- Dev server: `npm run dev`

Build and test must pass before you commit.

## How to extend

- **New resource**: add a store/repository module in `src/`, then register routes in `buildApp()`
  (or a Fastify plugin in `src/routes/<name>.ts` registered with `app.register`). Give every route a
  JSON `schema` for `body`/`params`/`querystring` and `response` - Fastify validates input and
  serialises output from it.
- **Imports**: relative imports need the `.js` extension (`import { x } from "./store.js"`) because of NodeNext.
- **Tests**: use `buildApp()` + `app.inject()` - no real port. Fresh app per test (`beforeEach`).
  Cover success, validation (400) and not-found (404) paths.
- **Persistence**: keep the `ItemStore` method shape and inject the real implementation via
  `buildApp(options, store)` so tests can keep the in-memory one.
- **Config & secrets**: environment variables only (`process.env`); never commit `.env`.
- Logging: use `request.log` / `app.log` (pino), not `console.log`.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
