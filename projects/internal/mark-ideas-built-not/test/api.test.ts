// @vitest-environment node
import { describe, expect, it } from "vitest";
import { createApp, greet } from "../server/app";

describe("API", () => {
  const app = createApp();

  it("reports health", async () => {
    const res = await app.request("/api/health");
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ status: "ok", service: "mark-ideas-built-not" });
  });

  it("greets by name", async () => {
    const res = await app.request("/api/greeting?name=Ada");
    expect(await res.json()).toEqual({ message: "Hello, Ada!" });
  });

  it("defaults to world", () => {
    expect(greet("  ")).toEqual({ message: "Hello, world!" });
  });

  it("returns JSON 404 for unknown API routes", async () => {
    const res = await app.request("/api/nope");
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ error: "not found" });
  });
});
