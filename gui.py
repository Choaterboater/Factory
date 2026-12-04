#!/usr/bin/env python3
"""Software Factory control panel: a local web page to run and watch the factory.

  python3 gui.py               # then open http://127.0.0.1:8765
  python3 gui.py --port 9000

Start or stop the autonomous loop, pick the AI tool, scan GitHub, queue trending repos, edit ideas,
and watch builds and the live log. Listens on this computer only (127.0.0.1).
"""
import argparse, json, os, signal, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import factory, loop

HERE = Path(__file__).resolve().parent
PAGE = HERE / "gui.html"
LOG = HERE / "loop.log"
LOOP_CMD = [sys.executable, str(HERE / "loop.py")]
SCAN_CMD = [sys.executable, str(HERE / "factory.py"), "scan", "--limit", "100"]

procs = {}  # "loop" / "scan" -> {"proc": Popen, "started": str, "args": list}


def running(name):
    p = procs.get(name)
    return bool(p) and p["proc"].poll() is None


def start(name, cmd):
    if running(name):
        return False
    with open(LOG, "a") as log:  # the child keeps its own copy of the handle
        log.write(f"\n=== {name} started {loop.now()}: {' '.join(cmd[2:])}\n")
        log.flush()
        proc = subprocess.Popen(cmd, cwd=HERE, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    procs[name] = {"proc": proc, "started": loop.now(), "args": cmd[2:]}
    return True


def stop(name):
    if not running(name):
        return False
    proc = procs[name]["proc"]
    os.killpg(proc.pid, signal.SIGTERM)  # the whole group: the AI tool the loop started goes too
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    with open(LOG, "a") as f:
        f.write(f"=== {name} stopped {loop.now()}\n")
    return True


def tail(path, n=120):
    if not path.exists():
        return []
    with open(path, "rb") as f:
        f.seek(max(0, f.seek(0, 2) - 64_000))
        return f.read().decode("utf-8", "replace").splitlines()[-n:]


def state():
    reg, builds = factory.load(), loop.load_json(loop.BUILDS, {})
    harnesses = loop.load_json(loop.HARNESSES, {})
    installed = {n for n, _ in loop.available(harnesses)}
    trending = sorted(reg.items(), key=lambda kv: -kv[1].get("stars_per_day", 0))[:60]
    return {
        "loop": {"running": running("loop"), **({k: procs["loop"][k] for k in ("started", "args")} if "loop" in procs else {})},
        "scanning": running("scan"),
        "log": tail(LOG),
        "builds": sorted(builds.values(), key=lambda b: b.get("finished", ""), reverse=True),
        "tools": [{"name": n, "installed": n in installed} for n in harnesses if not n.startswith("_")],
        "ideas": loop.IDEAS.read_text() if loop.IDEAS.exists() else "",
        "trending": [{"name": k, "url": e["url"], "stars": e["stars"], "per_day": e.get("stars_per_day", 0),
                      "language": e.get("language", ""), "description": e.get("description", ""),
                      "periods": e.get("periods", []), "build": (builds.get(f"repo:{k}") or {}).get("status", "")}
                     for k, e in trending],
        "repos": len(reg),
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep the terminal quiet
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        # Host check blocks DNS rebinding; requiring JSON blocks cross-site form posts (no CORS preflight answered).
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "forbidden host"})
        if self.path == "/":
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/state":
            return self.send(200, state())
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send(400, {"error": "bad json"})
        if self.path == "/api/loop/start":
            args = []
            if body.get("harness"):
                args += ["--harness", str(body["harness"])]
            if int(body.get("max_jobs") or 0) > 0:
                args += ["--max-jobs", str(int(body["max_jobs"]))]
            return self.send(200, {"ok": start("loop", LOOP_CMD + args)})
        if self.path == "/api/loop/stop":
            return self.send(200, {"ok": stop("loop")})
        if self.path == "/api/scan":
            return self.send(200, {"ok": start("scan", SCAN_CMD)})
        if self.path == "/api/ideas":
            text = str(body.get("text", ""))
            if body.get("append"):
                old = loop.IDEAS.read_text() if loop.IDEAS.exists() else ""
                text = old.rstrip("\n") + "\n" + text.strip() + "\n"
            loop.IDEAS.write_text(text)
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args(argv)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"Software Factory: http://127.0.0.1:{a.port}  (Ctrl+C to quit; stops the loop too)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop("loop"), stop("scan")


if __name__ == "__main__":
    main()
