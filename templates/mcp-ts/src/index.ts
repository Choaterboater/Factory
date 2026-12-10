#!/usr/bin/env node
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { createServer } from "./server.js";

const server = createServer();
await server.connect(new StdioServerTransport());
// stdout carries the protocol; diagnostics go to stderr.
console.error("{{project_name}} MCP server running on stdio");
