# Agent guide: {{project_title}}

Electron desktop app for customer `{{customer}}`, TypeScript compiled by `tsc` to CommonJS in `dist/`.

## Commands (run from this directory)

- Install: `npm install` (set `ELECTRON_SKIP_BINARY_DOWNLOAD=1` if you only need build/test)
- Build: `npm run build` · Test: `npm test`
- Smoke (needs the Electron binary and a display): `npm run smoke` -> prints `SMOKE OK`, exits 0
- Run: `npm start`

## How to add a feature (the IPC pattern)

1. Write the logic as a pure function in `src/main/handlers.ts` (or `src/main/<feature>.ts`) and unit test it in `test/`.
   Validate arguments - IPC input comes from the renderer and is untrusted.
2. Register it in `registerIpc()` in `src/main/main.ts`: `ipcMain.handle("<area>:<action>", (_e, arg) => fn(arg))`.
3. Add the method to `DesktopApi` in `src/types.ts`.
4. Expose it in `src/preload/preload.ts` via `ipcRenderer.invoke("<area>:<action>", ...)`.
5. Call `window.api.<method>()` from `src/renderer/renderer.ts`.

## Rules

- Keep `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`. Never expose `ipcRenderer` itself.
- The preload is sandboxed: it may only `require("electron")` - no local imports except `import type`.
- `src/renderer/renderer.ts` is a classic script: no runtime `import`/`export` (types via `global.d.ts`).
  If the UI grows, switch the renderer to Vite + React and load its build output instead.
- Keep the CSP in `renderer/index.html` strict (no inline scripts, no remote origins).
- Relative imports in `src/main` need `.js` extensions (`module: NodeNext`).

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
