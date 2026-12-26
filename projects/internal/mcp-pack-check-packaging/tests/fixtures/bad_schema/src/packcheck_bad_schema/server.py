"""Fixture: a stdlib JSON-RPC stdio MCP server with one tool whose inputSchema is invalid."""

import json
import sys

TOOL = {
    "name": "bad_tool",
    "description": "Has an invalid schema.",
    "inputSchema": {"type": "objekt"},
}


def _send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        if "id" not in msg:
            continue
        method = msg.get("method")
        if method == "initialize":
            result = {
                "protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "packcheck-bad-schema", "version": "0.1.0"},
            }
            _send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [TOOL]}})
        else:
            _send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Method not found"}})
