import Fastify, { type FastifyInstance, type FastifyServerOptions } from "fastify";
import { ItemStore, type ItemInput } from "./store.js";

const itemSchema = {
  type: "object",
  required: ["id", "name", "notes"],
  properties: {
    id: { type: "integer" },
    name: { type: "string" },
    notes: { type: "string" },
  },
} as const;

const itemInputSchema = {
  type: "object",
  required: ["name"],
  additionalProperties: false,
  properties: {
    name: { type: "string", minLength: 1, maxLength: 200 },
    notes: { type: "string", default: "" },
  },
} as const;

const idParams = {
  type: "object",
  required: ["id"],
  properties: { id: { type: "integer" } },
} as const;

export function buildApp(
  options: FastifyServerOptions = {},
  store: ItemStore = new ItemStore(),
): FastifyInstance {
  const app = Fastify(options);

  app.get("/health", async () => ({ status: "ok", service: "{{project_name}}" }));

  app.get("/items", { schema: { response: { 200: { type: "array", items: itemSchema } } } }, async () =>
    store.list(),
  );

  app.post<{ Body: ItemInput }>(
    "/items",
    { schema: { body: itemInputSchema, response: { 201: itemSchema } } },
    async (request, reply) => reply.code(201).send(store.create(request.body)),
  );

  app.get<{ Params: { id: number } }>(
    "/items/:id",
    { schema: { params: idParams, response: { 200: itemSchema } } },
    async (request, reply) => {
      const item = store.get(request.params.id);
      return item ?? reply.code(404).send({ error: "item not found" });
    },
  );

  app.delete<{ Params: { id: number } }>(
    "/items/:id",
    { schema: { params: idParams } },
    async (request, reply) =>
      store.delete(request.params.id)
        ? reply.code(204).send()
        : reply.code(404).send({ error: "item not found" }),
  );

  return app;
}
