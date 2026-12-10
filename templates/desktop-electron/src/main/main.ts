import { app, BrowserWindow, ipcMain } from "electron";
import path from "node:path";
import { buildAppInfo, textStats } from "./handlers.js";

// `--smoke` loads the window hidden, checks the renderer reached main over IPC, prints the result and exits.
const smoke = process.argv.includes("--smoke");

function registerIpc(): void {
  ipcMain.handle("app:info", () =>
    buildAppInfo(app.getName(), app.getVersion(), process.platform, process.versions),
  );
  ipcMain.handle("text:stats", (_event, text: unknown) => textStats(text));
}

function createWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 960,
    height: 640,
    show: false,
    title: "{{project_title}}",
    webPreferences: {
      preload: path.join(__dirname, "../preload/preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
    },
  });

  // Never navigate away from the bundled UI or open new windows from it.
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));

  if (smoke) {
    win.webContents.once("did-fail-load", (_event, code, description) => {
      console.error(`SMOKE FAIL: load failed (${code} ${description})`);
      app.exit(1);
    });
    win.webContents.once("did-finish-load", async () => {
      // Wait until the renderer has filled #app-info through preload -> IPC -> main.
      const text: string = await win.webContents.executeJavaScript(`new Promise((resolve) => {
        const deadline = Date.now() + 10000;
        const check = () => {
          const t = document.getElementById("app-info")?.textContent ?? "";
          if (t !== "Loading..." || Date.now() > deadline) resolve(t);
          else setTimeout(check, 50);
        };
        check();
      })`);
      const ok = text.includes("Electron") && !text.startsWith("Failed");
      console.log(ok ? `SMOKE OK: ${text}` : `SMOKE FAIL: ${text}`);
      app.exit(ok ? 0 : 1);
    });
  } else {
    win.once("ready-to-show", () => win.show());
  }

  void win.loadFile(path.join(__dirname, "../../renderer/index.html"));
  return win;
}

app.whenReady().then(() => {
  registerIpc();
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
