import type { AppInfo, TextStats } from "../types.js";

// Pure functions behind the IPC handlers: no Electron imports, so Vitest can test them directly.

export function buildAppInfo(
  name: string,
  version: string,
  platform: string,
  versions: Partial<Record<"electron" | "chrome" | "node", string>>,
): AppInfo {
  return {
    name,
    version,
    platform,
    electron: versions.electron ?? "unknown",
    chrome: versions.chrome ?? "unknown",
    node: versions.node ?? "unknown",
  };
}

/** IPC input comes from the renderer, so validate it instead of trusting the type. */
export function textStats(text: unknown): TextStats {
  if (typeof text !== "string") {
    throw new TypeError("text must be a string");
  }
  return {
    characters: text.length,
    words: text.split(/\s+/).filter(Boolean).length,
    lines: text ? text.split(/\r?\n/).length : 0,
  };
}
