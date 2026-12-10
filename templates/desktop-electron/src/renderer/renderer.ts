// Loaded as a classic <script> in a sandboxed page: no imports/exports here (types come from global.d.ts).

function byId<T extends HTMLElement>(id: string): T {
  const el = document.getElementById(id);
  if (!el) throw new Error(`missing #${id}`);
  return el as T;
}

async function showAppInfo(): Promise<void> {
  const info = await window.api.getAppInfo();
  byId("app-info").textContent =
    `${info.name} ${info.version} · Electron ${info.electron} · Chrome ${info.chrome} · Node ${info.node} · ${info.platform}`;
}

function wireStatsForm(): void {
  const form = byId<HTMLFormElement>("stats-form");
  const input = byId<HTMLTextAreaElement>("stats-input");
  const output = byId("stats-output");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const stats = await window.api.textStats(input.value);
    output.textContent = `${stats.characters} characters · ${stats.words} words · ${stats.lines} lines`;
  });
}

window.addEventListener("DOMContentLoaded", () => {
  wireStatsForm();
  showAppInfo().catch((err: unknown) => {
    byId("app-info").textContent = `Failed to load app info: ${String(err)}`;
  });
});
