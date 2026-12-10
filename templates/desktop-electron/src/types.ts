export interface AppInfo {
  name: string;
  version: string;
  platform: string;
  electron: string;
  chrome: string;
  node: string;
}

export interface TextStats {
  characters: number;
  words: number;
  lines: number;
}

/** The API the preload script exposes to the renderer as `window.api`. */
export interface DesktopApi {
  getAppInfo(): Promise<AppInfo>;
  textStats(text: string): Promise<TextStats>;
}
