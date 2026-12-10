import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

export interface TextStats {
  characters: number;
  words: number;
  lines: number;
}

export function textStats(text: string): TextStats {
  return {
    characters: text.length,
    words: text.split(/\s+/).filter(Boolean).length,
    lines: text ? text.split(/\r?\n/).length : 0,
  };
}

/** Build the server without connecting a transport, so tests can attach an in-memory client. */
export function createServer(): McpServer {
  const server = new McpServer({ name: "{{project_name}}", version: "0.1.0" });

  server.registerTool(
    "text_stats",
    {
      title: "Text statistics",
      description: "Count characters, words and lines in a piece of text.",
      inputSchema: { text: z.string().describe("The text to analyse") },
      outputSchema: { characters: z.number(), words: z.number(), lines: z.number() },
    },
    async ({ text }) => {
      const stats = textStats(text);
      return {
        content: [{ type: "text", text: JSON.stringify(stats) }],
        structuredContent: { ...stats },
      };
    },
  );

  return server;
}
