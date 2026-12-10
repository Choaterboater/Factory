# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `api-node-ts` (Fastify + TypeScript REST API)

## Quick start

```sh
npm install
npm run dev          # http://127.0.0.1:3000 with reload
npm test
npm run build && npm start
```

`PORT` and `HOST` environment variables override the defaults (3000 / 127.0.0.1; use `HOST=0.0.0.0` in containers).

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness probe |
| GET | `/items` | List items |
| POST | `/items` | Create an item (`{"name": "...", "notes": "..."}`) |
| GET | `/items/:id` | Fetch one item |
| DELETE | `/items/:id` | Delete an item |

## Layout

```
src/app.ts     # buildApp(): routes + JSON schemas (no listening; used by tests)
src/store.ts   # in-memory storage (swap for a database)
src/server.ts  # process entry: listen + graceful shutdown
test/          # Vitest, using app.inject()
```
