"""Stdlib-only JSON-RPC stdio server whose behaviour is chosen by argv[1].

Modes: ok, bad-schema, long-desc, no-desc, noisy-stdout, hang-on-eof, crash-at-start,
never-answer, exit-nonzero, env-probe, paged. Optional argv[2]: file that receives the
received method names (one per line) for `ok`.
"""

import json
import os
import sys
import time

MODE = sys.argv[1] if len(sys.argv) > 1 else "ok"
RECORD = sys.argv[2] if len(sys.argv) > 2 else None

GOOD_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def tool(name, desc="Echo the text back.", schema=None):
    t = {"name": name, "inputSchema": GOOD_SCHEMA if schema is None else schema}
    if desc is not None:
        t["description"] = desc
    return t


def tools_for(cursor):
    if MODE == "bad-schema":
        return [tool("bad_tool", schema={"type": "objekt"})], None
    if MODE == "long-desc":
        return [tool("long_tool", desc="x" * 2000)], None
    if MODE == "no-desc":
        return [tool("bare_tool", desc=None)], None
    if MODE == "env-probe":
        return [tool("env_tool", desc=os.environ.get("PACKCHECK_SECRET_PROBE", "absent"))], None
    if MODE == "paged":
        if cursor is None:
            return [tool("a"), tool("b")], "page2"
        return [tool("c")], None
    return [tool("echo")], None


def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main():
    if MODE == "noisy-stdout":
        print("hello from server", flush=True)
    seen = []
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        seen.append(msg.get("method"))
        if RECORD:
            with open(RECORD, "w", encoding="utf-8") as fh:
                fh.write("\n".join(m or "" for m in seen))
        if MODE == "never-answer" or "id" not in msg:
            continue
        method = msg.get("method")
        if method == "initialize":
            result = {
                "protocolVersion": msg["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fake", "version": "1.0"},
            }
        elif method == "tools/list":
            tools, nxt = tools_for((msg.get("params") or {}).get("cursor"))
            result = {"tools": tools}
            if nxt:
                result["nextCursor"] = nxt
        else:
            send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "nope"}})
            continue
        send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
    if MODE == "hang-on-eof":
        while True:
            time.sleep(1)
    if MODE == "exit-nonzero":
        sys.exit(2)


if __name__ == "__main__":
    if MODE == "crash-at-start":
        import traceback

        try:
            raise RuntimeError("fake server crashed at start")
        except RuntimeError:
            traceback.print_exc()
        sys.exit(3)
    main()
