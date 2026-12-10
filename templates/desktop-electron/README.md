# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `desktop-electron` (Electron + TypeScript)

## Quick start

```sh
npm install
npm start          # build + launch the app
npm test           # Vitest unit tests for main-process handlers
npm run build      # typecheck + compile to dist/
npm run smoke      # after build: launch hidden, verify the preload bridge, exit 0/1
```

## Layout

| Path | Process | What |
|------|---------|------|
| `src/main/main.ts` | main | Window creation, IPC registration, `--smoke` mode |
| `src/main/handlers.ts` | main | Pure logic behind IPC handlers (unit tested) |
| `src/preload/preload.ts` | preload (sandboxed) | Exposes `window.api` via `contextBridge` |
| `src/renderer/renderer.ts` | renderer | UI logic (classic script, no Node access) |
| `renderer/index.html` | renderer | Markup + Content-Security-Policy |
| `src/types.ts` | shared | `DesktopApi` contract between preload and renderer |

Security defaults: `contextIsolation`, `sandbox`, no `nodeIntegration`, strict CSP, navigation and `window.open` blocked.

## Packaging

Add [Electron Forge](https://www.electronforge.io/) or electron-builder when you need installers
(`npx electron-forge import`).
