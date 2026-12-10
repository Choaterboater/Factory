# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `web-react-vite` (Vite + React client, Hono API)

## Quick start

```sh
npm install
npm run dev        # API on :8787 (tsx watch) + Vite on :5173, /api proxied
npm test           # Vitest: React components (jsdom) + API routes (node)
npm run build      # typecheck, client -> dist/, server -> dist-server/
npm start          # production: one Node process serves the API and dist/
```

## Layout

| Path | What |
|------|------|
| `src/` | React client (`App.tsx`, `api.ts` fetch helpers) |
| `server/app.ts` | Hono API routes (`/api/health`, `/api/greeting`) |
| `server/index.ts` | Node entry: mounts static files and listens on `PORT` |
| `test/` | Vitest tests |

## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `PORT` / `API_PORT` | `8787` | API/server port (Vite proxies `/api` to `API_PORT` in dev) |
