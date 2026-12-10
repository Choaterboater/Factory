import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/app.js";

describe("{{project_name}} API", () => {
  let app: FastifyInstance;

  beforeEach(async () => {
    app = buildApp();
    await app.ready();
  });

  afterEach(async () => {
    await app.close();
  });

  it("reports health", async () => {
    const res = await app.inject({ method: "GET", url: "/health" });
    expect(res.statusCode).toBe(200);
    expect(res.json()).toMatchObject({ status: "ok" });
  });

  it("creates, reads and deletes an item", async () => {
    const created = await app.inject({ method: "POST", url: "/items", payload: { name: "first" } });
    expect(created.statusCode).toBe(201);
    const item = created.json();
    expect(item).toEqual({ id: 1, name: "first", notes: "" });

    expect((await app.inject({ method: "GET", url: "/items" })).json()).toEqual([item]);
    expect((await app.inject({ method: "GET", url: `/items/${item.id}` })).json()).toEqual(item);
    expect((await app.inject({ method: "DELETE", url: `/items/${item.id}` })).statusCode).toBe(204);
    expect((await app.inject({ method: "GET", url: `/items/${item.id}` })).statusCode).toBe(404);
  });

  it("rejects invalid input", async () => {
    const res = await app.inject({ method: "POST", url: "/items", payload: { name: "" } });
    expect(res.statusCode).toBe(400);
  });
});
