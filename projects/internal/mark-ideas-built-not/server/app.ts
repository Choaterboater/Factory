import { Hono } from "hono";

export interface Greeting {
  message: string;
}

export function greet(name: string): Greeting {
  const who = name.trim() || "world";
  return { message: `Hello, ${who}!` };
}

/** API routes only - static files are mounted in index.ts so the app stays easy to test. */
export function createApp(): Hono {
  const app = new Hono();

  app.get("/api/health", (c) => c.json({ status: "ok", service: "mark-ideas-built-not" }));

  app.get("/api/greeting", (c) => c.json(greet(c.req.query("name") ?? "")));

  app.notFound((c) =>
    c.req.path.startsWith("/api/") ? c.json({ error: "not found" }, 404) : c.text("Not found", 404),
  );

  return app;
}
