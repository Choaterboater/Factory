import { contextBridge, ipcRenderer } from "electron";
import type { DesktopApi } from "../types.js";

// Sandboxed preloads can only require "electron" (and a few Node polyfills), so keep this file self-contained.
const api: DesktopApi = {
  getAppInfo: () => ipcRenderer.invoke("app:info"),
  textStats: (text: string) => ipcRenderer.invoke("text:stats", text),
};

contextBridge.exposeInMainWorld("api", api);
