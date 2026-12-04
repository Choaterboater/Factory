import http.client, io, json, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

import factory, gui, loop


class GuiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "registry.json").write_text(json.dumps({"a/b": {"url": "https://github.com/a/b", "stars": 7, "stars_per_day": 7.0,
                                                             "periods": ["daily"], "description": "<script>x</script>"}}))
        (d / "harnesses.json").write_text(json.dumps({"py": {"cmd": ["python3"]}, "gone": {"cmd": ["no-such-ai"]}}))
        (d / "pipeline.json").write_text((Path(gui.__file__).parent / "pipeline.json").read_text())
        self.patches = [mock.patch.object(factory, "REGISTRY", d / "registry.json"),
                        mock.patch.object(loop, "HARNESSES", d / "harnesses.json"),
                        mock.patch.object(loop, "PIPELINE", d / "pipeline.json"), mock.patch.object(loop, "HERE", d),
                        mock.patch.object(loop, "BUILDS", d / "builds.json"), mock.patch.object(loop, "IDEAS", d / "ideas.txt"),
                        mock.patch.object(gui, "LOG", d / "loop.log"), mock.patch.object(gui, "HERE", d),
                        mock.patch.object(gui, "LOOP_CMD", [sys.executable, "-c", "import time; print('looping', flush=True); time.sleep(60)"]),
                        mock.patch.dict(gui.procs, clear=True)]
        for p in self.patches: p.start()
        self.server = gui.ThreadingHTTPServer(("127.0.0.1", 0), gui.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        gui.stop("loop")
        self.server.shutdown()
        self.server.server_close()
        for p in self.patches: p.stop()
        self.tmp.cleanup()

    def req(self, method, path, body=None, ctype="application/json", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if body is not None:
            headers["Content-Type"] = ctype
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = c.getresponse()
        data = r.read()
        return r.status, (json.loads(data) if r.getheader("Content-Type") == "application/json" else data)

    def test_page_and_state(self):
        status, page = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Software Factory", page)
        status, s = self.req("GET", "/api/state")
        self.assertEqual((s["repos"], s["loop"]["running"], s["builds"]), (1, False, []))
        self.assertEqual([(t["name"], t["ready"], t["installed"], t["enabled"], t["has_model"]) for t in s["tools"]],
                         [("py", True, True, True, False), ("gone", False, False, True, False)])
        self.assertEqual(s["trending"][0]["description"], "<script>x</script>")  # raw: the page escapes it
        self.assertEqual([r["role"] for r in s["pipeline"]["roles"]], ["researcher", "reverse-engineer", "planner", "builder",
                                                                      "tester", "reviewer", "security", "fixer", "shipper"])
        self.assertEqual({x["name"]: x["key"] for x in s["sources"]}["firecrawl"], "FIRECRAWL_API_KEY")

    def test_blocks_other_hosts_and_non_json_posts(self):
        self.assertEqual(self.req("GET", "/api/state", host="evil.example:80")[0], 403)
        self.assertEqual(self.req("POST", "/api/loop/start", {}, ctype="text/plain")[0], 403)
        self.assertEqual(self.req("POST", "/api/nope", {})[0], 404)
        self.assertFalse(gui.running("loop"))

    def test_ideas_save_and_append(self):
        self.req("POST", "/api/ideas", {"text": "first idea\n"})
        self.req("POST", "/api/ideas", {"append": True, "text": "second idea"})
        self.assertEqual((loop.IDEAS).read_text(), "first idea\nsecond idea\n")
        self.assertEqual(self.req("GET", "/api/state")[1]["ideas"], "first idea\nsecond idea\n")

    def test_save_tools_order_and_switch(self):
        rows = [{"name": "gone", "enabled": True}, {"name": "py", "enabled": False}]
        self.assertEqual(self.req("POST", "/api/tools", {"tools": rows}), (200, {"ok": True, "error": None}))
        cfg = json.loads(loop.HARNESSES.read_text())
        self.assertEqual((list(cfg), cfg["py"]), (["gone", "py"], {"cmd": ["python3"], "enabled": False}))
        tools = self.req("GET", "/api/state")[1]["tools"]
        self.assertEqual([(t["name"], t["ready"], t["installed"]) for t in tools], [("gone", False, False), ("py", False, True)])
        for bad in ([rows[0]], ["py", "gone"]):
            self.assertEqual(self.req("POST", "/api/tools", {"tools": bad})[0], 400)

    def test_save_pipeline_roles_and_rounds(self):
        pipe = self.req("GET", "/api/state")[1]["pipeline"]
        roles = [{k: r[k] for k in ("role", "enabled", "tool", "model", "timeout", "prompt")} for r in pipe["roles"]]
        roles[0].update(enabled=False, tool="py", model="opus-5.5", timeout=600, prompt="Plan it in SPEC.md, briefly please.")
        next(r for r in roles if r["role"] == "builder")["enabled"] = False  # the builder cannot be switched off
        next(r for r in roles if r["role"] == "researcher").update(days=14, sources=["github", "reddit"])
        self.assertEqual(self.req("POST", "/api/pipeline", {"rounds": 1, "roles": roles}), (200, {"ok": True, "error": None}))
        saved = json.loads(loop.PIPELINE.read_text())
        self.assertEqual(saved["rounds"], 1)
        self.assertEqual({k: saved["roles"][0][k] for k in ("enabled", "tool", "model", "timeout", "output", "days", "sources")},
                         {"enabled": False, "tool": "py", "model": "opus-5.5", "timeout": 600, "output": "RESEARCH.md",
                          "days": 14, "sources": ["reddit", "github"]})  # kept in the standard order
        self.assertTrue(next(r for r in saved["roles"] if r["role"] == "builder")["enabled"])
        # it only guards against a broken config, not against the person running it:
        # an empty prompt, a non-number, or a changed role set is refused; model/tool/length aren't policed
        self.assertEqual(self.req("POST", "/api/pipeline", {"rounds": 1, "roles": [{**roles[0], "prompt": " "}] + roles[1:]})[0], 400)
        self.assertEqual(self.req("POST", "/api/pipeline", {"rounds": "lots", "roles": roles})[0], 400)
        self.assertEqual(self.req("POST", "/api/pipeline", {"rounds": 1, "roles": roles[1:]})[0], 400)
        self.assertEqual(json.loads(loop.PIPELINE.read_text()), saved)  # rejected saves change nothing
        # anything reasonable goes through: no model/tool/length policing, and unknown research sources are quietly dropped
        self.assertEqual(self.req("POST", "/api/pipeline", {"rounds": 1,
            "roles": [{**roles[0], "model": "any/model:1", "timeout": 5}] + roles[1:]})[1]["ok"], True)
        over = [{**r, "sources": ["reddit", "myspace"]} if r["role"] == "researcher" else r for r in roles]
        self.req("POST", "/api/pipeline", {"rounds": 1, "roles": over})
        self.assertEqual(json.loads(loop.PIPELINE.read_text())["roles"][0]["sources"], ["reddit"])

    def test_save_publish_config(self):
        pipe = self.req("GET", "/api/state")[1]["pipeline"]
        keys = lambda r: ("role", "enabled", "tool", "model", "timeout", "prompt") + (("days", "sources") if r["role"] == "researcher" else ())
        roles = [{k: r[k] for k in keys(r)} for r in pipe["roles"]]
        body = {"rounds": pipe["rounds"], "roles": roles, "publish": {"enabled": True, "owner": "me-co", "private": False}}
        self.assertEqual(self.req("POST", "/api/pipeline", body)[1], {"ok": True, "error": None})
        pub = json.loads(loop.PIPELINE.read_text())["publish"]
        self.assertEqual(pub, {"enabled": True, "owner": "me-co", "private": False, "prefix": "app-"})
        self.assertEqual(self.req("GET", "/api/state")[1]["pipeline"]["publish"]["owner"], "me-co")
        self.assertEqual(self.req("POST", "/api/pipeline", {**body, "publish": {"enabled": True, "owner": ""}})[0], 400)
        self.assertIn("gh", self.req("GET", "/api/state")[1])

    def test_current_job_from_log(self):
        log = ["=== loop started x", "[2026-01-01T00:00:00Z] idea:todo app", "  tester: codex started",
               "  tester: codex: failed, NO OUTPUT", "  tester: claude-code started"]
        self.assertEqual({k: v for k, v in gui.current(log).items() if k != "harness_started"},
                         {"key": "idea:todo app", "started": "2026-01-01T00:00:00Z", "role": "tester", "harness": "claude-code"})
        self.assertNotIn("harness", gui.current(log + ["  tester: claude-code: ok, PASS"]))
        self.assertEqual(gui.current(log + ["=== loop started y"]), {})

    def test_start_and_stop_loop(self):
        self.assertTrue(self.req("POST", "/api/loop/start", {"harness": "py", "max_jobs": 2})[1]["ok"])
        self.assertFalse(self.req("POST", "/api/loop/start", {})[1]["ok"])  # already running
        self.assertEqual(gui.procs["loop"]["args"][-4:], ["--harness", "py", "--max-jobs", "2"])
        for _ in range(50):
            if "looping" in "\n".join(self.req("GET", "/api/state")[1]["log"]):
                break
            time.sleep(0.1)
        s = self.req("GET", "/api/state")[1]
        self.assertTrue(s["loop"]["running"])
        self.assertIn("looping", "\n".join(s["log"]))
        self.assertTrue(self.req("POST", "/api/loop/stop", {})[1]["ok"])
        s = self.req("GET", "/api/state")[1]
        self.assertFalse(s["loop"]["running"])
        self.assertIn("=== loop stopped", s["log"][-1])


if __name__ == "__main__":
    unittest.main()
