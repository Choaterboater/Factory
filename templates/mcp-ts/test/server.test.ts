import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js";
import { createServer, textStats } from "../src/server.js";

describe("textStats", () => {
  it("counts characters, words and lines", () => {
    expect(textStats("hello world\nsecond line")).toEqual({ characters: 23, words: 4, lines: 2 });
    expect(textStats("")).toEqual({ characters: 0, words: 0, lines: 0 });
  });
});

describe("{{project_name}} MCP server", () => {
  let client: Client;

  beforeEach(async () => {
    const server = createServer();
    client = new Client({ name: "test-client", version: "0.0.0" });
    const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
    await Promise.all([server.connect(serverTransport), client.connect(clientTransport)]);
  });

  afterEach(async () => {
    await client.close();
  });

  it("lists the text_stats tool", async () => {
    const { tools } = await client.listTools();
    expect(tools.map((t) => t.name)).toContain("text_stats");
  });

  it("calls text_stats", async () => {
    const result = await client.callTool({ name: "text_stats", arguments: { text: "one two three" } });
    expect(result.isError).toBeFalsy();
    expect(result.structuredContent).toEqual({ characters: 13, words: 3, lines: 1 });
  });
});
