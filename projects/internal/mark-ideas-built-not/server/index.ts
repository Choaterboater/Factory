import { serve } from "@hono/node-server";
import { serveStatic } from "@hono/node-server/serve-static";
import { createApp } from "./app.js";

const port = Number(process.env.PORT ?? process.env.API_PORT ?? 8787);
const app = createApp();

// In production the API also serves the built client from ./dist (relative to the working directory).
app.use("/*", serveStatic({ root: "./dist" }));
app.get("*", serveStatic({ path: "./dist/index.html" }));

serve({ fetch: app.fetch, port }, (info) => {
  console.log(`mark-ideas-built-not listening on http://localhost:${info.port}`);
});
