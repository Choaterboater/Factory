#!/usr/bin/env python3
"""Software Factory control panel: a local web page to run and watch the factory.

  python3 gui.py               # then open http://127.0.0.1:8765
  python3 gui.py --port 9000

Start or stop the autonomous loop, set up the assembly line (which AI tool does each role, its model,
time limit and instructions), scan GitHub, queue trending repos, edit ideas, and watch builds and the live log. Listens on this computer only (127.0.0.1).
"""
import argparse, json, os, re, shutil, signal, subprocess, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import factory, loop, research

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


def current(log):
    """The job, role and tool the loop is working on, read from its log: {key, started, role, harness, harness_started}."""
    cur = {}
    for line in log:
        if line.startswith("=== loop started"):
            cur = {}
        elif m := re.match(r"^\[(\S+)\] ((?:idea|repo):.*)$", line):
            cur = {"key": m[2], "started": m[1]}
        elif cur and (m := re.match(r"^  (\S+): (\S+) started$", line)):
            cur.update(role=m[1], harness=m[2], harness_started=loop.now())  # approximate if the panel opened mid-step
        elif cur and re.match(r"^  \S+: \S+: ", line):
            cur.pop("role", None), cur.pop("harness", None)
    return cur


MODEL = re.compile(r"[\w.:/@+-]{0,100}")


def save_tools(rows):
    """Apply the panel's tool settings (order, on/off) to harnesses.json. Returns an error or None."""
    cfg = loop.load_json(loop.HARNESSES, {})
    names = [n for n in cfg if not n.startswith("_")]
    if not all(isinstance(r, dict) for r in rows) or sorted(str(r.get("name")) for r in rows) != sorted(names):
        return "the tool list changed; reload the page"
    out = {k: v for k, v in cfg.items() if k.startswith("_")}
    for r in rows:
        out[r["name"]] = {**cfg[r["name"]], "enabled": bool(r.get("enabled", True))}
    loop.HARNESSES.write_text("{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in out.items()) + "\n}\n")
    return None


def save_pipeline(body):
    """Apply the panel's assembly line settings to pipeline.json. Returns an error or None."""
    pipe, tools = loop.load_json(loop.PIPELINE, {}), [n for n in loop.load_json(loop.HARNESSES, {}) if not n.startswith("_")]
    old, rows = {r["role"]: r for r in pipe.get("roles", [])}, body.get("roles") or []
    if not all(isinstance(r, dict) for r in rows) or sorted(str(r.get("role")) for r in rows) != sorted(old):
        return "the roles changed; reload the page"
    rounds = body.get("rounds")
    if not (isinstance(rounds, int) and 0 <= rounds <= 10):
        return "fix rounds must be 0 to 10"
    roles = []
    for r in rows:
        name, model, timeout, prompt = r["role"], str(r.get("model") or "").strip(), r.get("timeout"), str(r.get("prompt") or "").strip()
        if r.get("tool") and r["tool"] not in tools:
            return f"{name}: unknown tool {r['tool']}"
        if not MODEL.fullmatch(model):
            return f"{name}: model names use letters, digits and . : / @ + - _ only"
        if timeout is not None and not (isinstance(timeout, int) and 60 <= timeout <= 86400):
            return f"{name}: time limit must be 1 to 1440 minutes"
        if not 20 <= len(prompt) <= 4000:
            return f"{name}: instructions must be 20 to 4000 characters"
        row = {**old[name], "enabled": bool(r.get("enabled", True)) or name == "builder", "tool": r.get("tool") or "",
               "model": model, "timeout": timeout, "prompt": prompt}
        if "days" in r or "sources" in r:
            days, sources = r.get("days"), r.get("sources")
            if not (isinstance(days, int) and 1 <= days <= 365):
                return f"{name}: look back 1 to 365 days"
            if not isinstance(sources, list) or not set(sources) <= set(research.SOURCES):
                return f"{name}: unknown research source"
            row.update(days=days, sources=[x for x in research.SOURCES if x in sources])
        roles.append(row)
    out = {**pipe, "rounds": rounds, "roles": roles}
    if "publish" in body:
        pub = body["publish"] or {}
        owner = str(pub.get("owner") or "").strip()
        if owner and not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", owner):
            return "GitHub owner: letters, digits and hyphens only"
        if pub.get("enabled") and not owner:
            return "set a GitHub owner to publish to"
        out["publish"] = {**pipe.get("publish", {}), "enabled": bool(pub.get("enabled")), "owner": owner,
                          "private": bool(pub.get("private", True)), "prefix": pipe.get("publish", {}).get("prefix", "app-")}
    loop.PIPELINE.write_text(json.dumps(out, indent=2) + "\n")
    return None


def state():
    reg, builds = factory.load(), loop.load_json(loop.BUILDS, {})
    harnesses = loop.load_json(loop.HARNESSES, {})
    ready = {n for n, _ in loop.available(harnesses)}
    log = tail(LOG)
    trending = sorted(reg.items(), key=lambda kv: -kv[1].get("stars_per_day", 0))[:60]
    return {
        "loop": {"running": running("loop"), "current": current(log) if running("loop") else {},
                 **({k: procs["loop"][k] for k in ("started", "args")} if "loop" in procs else {})},
        "scanning": running("scan"),
        "now": loop.now(),
        "log": log,
        "builds": sorted(builds.values(), key=lambda b: b.get("finished", ""), reverse=True),
        "tools": [{"name": n, "ready": n in ready, "enabled": h.get("enabled", True) is not False,
                   "installed": n in ready or (h.get("enabled") is False and bool(loop.available({n: {**h, "enabled": True}}))),
                   "has_model": bool(h.get("model_flag")), "roles": h.get("roles"), "program": h["cmd"][0]}
                  for n, h in harnesses.items() if not n.startswith("_")],
        "pipeline": loop.load_json(loop.PIPELINE, {"rounds": 0, "roles": []}),
        "gh": bool(shutil.which("gh")),
        "sources": [{"name": n, "label": research.NAMES[n], "key": research.KEYS.get(n), "key_set": bool(os.environ.get(research.KEYS.get(n, "")))}
                    for n in research.SOURCES],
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
        if self.path == "/api/tools":
            err = save_tools(body.get("tools") or [])
            return self.send(400 if err else 200, {"ok": not err, "error": err})
        if self.path == "/api/pipeline":
            err = save_pipeline(body)
            return self.send(400 if err else 200, {"ok": not err, "error": err})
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
