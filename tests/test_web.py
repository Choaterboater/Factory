import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import os
import shutil
import tempfile
import unittest
from contextlib import closing
from unittest import mock

from fastapi.testclient import TestClient

from factory import agents, config, crm, daemon, db, pipeline, state, taskq
from factory.engines import FakeEngine
from factory.web.app import create_app

from test_pipeline import FakeGit, worker


def opendb():
    return closing(state.open_db())


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-web-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.client = TestClient(create_app())

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def ok(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, f"{url}: {r.text[:800]}")
        return r.text

    def build_one(self):
        """Run the whole FakeEngine pipeline once so every page has real data to render."""
        with opendb() as conn:
            crm.add_customer(conn, "Acme Corp", slug="acme", status="active")
            crm.add_request(conn, "acme", "MCP server that returns the weather")
            gid = daemon.intake(conn)[0]
            build = pipeline.run_job(conn, gid, engine=FakeEngine(reply=worker(review_fails=1)), exec=FakeGit(),
                                     gate_runner=lambda *a: (0, "ok"), roster=agents.list_agents(), repo=self.home,
                                     research_get=lambda *a, **k: {})
            state.add_idea(conn, "A CLI that tidies downloads", source="scout")
            run_id = conn.execute("SELECT MAX(id) FROM runs").fetchone()[0]
        return gid, build, run_id

    def test_every_page_renders_with_data(self):
        gid, build, run_id = self.build_one()
        self.assertEqual(build["status"], "pass", build.get("error"))
        home = self.ok("/")
        self.assertIn("/agents/relay/icon.svg", home)
        self.assertIn("Factory floor", home)
        for url in ["/agents", "/agents/relay", "/tasks", f"/tasks/{gid}", "/customers", "/customers/acme",
                    "/projects", "/pipeline", "/builds", f"/builds/{build['id']}", "/logs", f"/runs/{run_id}",
                    "/trending", "/ideas", "/usage", "/partials/agents?compact=1", "/partials/board", "/api/status"]:
            self.ok(url)
        self.assertIn("FAIL", self.ok(f"/builds/{build['id']}"))  # the failed review round is on the timeline
        self.assertIn("pull/4242", self.ok("/projects"))
        icon = self.client.get("/agents/relay/icon.svg")
        self.assertEqual(icon.headers["content-type"], "image/svg+xml")
        self.assertEqual(self.client.get("/agents/nobody").status_code, 404)

    def test_signed_out_banner_and_build_buttons(self):
        gid, build, _ = self.build_one()
        bid = build["id"]
        self.assertNotIn("GitHub is signed out", self.ok("/"))
        with opendb() as conn:
            state.put(conn, "github:auth", {"ok": False, "detail": "The token in keyring is invalid."})
            state.update_build(conn, bid, status="unshipped", pr_url=None, error="pr create failed: HTTP 401")
        self.assertIn("GitHub is signed out", self.ok("/"))
        page = self.ok(f"/builds/{bid}")
        self.assertIn(f"/builds/{bid}/ship", page)
        self.assertNotIn(f"/builds/{bid}/retry", page)
        self.assertEqual(self.client.post(f"/builds/{bid}/retry").status_code, 400)  # built: ship it, don't redo it
        with mock.patch.object(pipeline.github, "ship", return_value={"branch": "b", "pr_url": "https://x/pull/7"}):
            r = self.client.post(f"/builds/{bid}/ship", follow_redirects=False)
        self.assertEqual(r.headers["location"], f"/builds/{bid}")
        with opendb() as conn:
            self.assertEqual(state.get_build(conn, bid)["pr_url"], "https://x/pull/7")
            state.update_build(conn, bid, status="fail", pr_url=None)
            db.update_task(conn, gid, status="failed")
        self.assertIn(f"/builds/{bid}/retry", self.ok(f"/builds/{bid}"))
        self.client.post(f"/builds/{bid}/retry")
        with opendb() as conn:
            self.assertEqual(db.get_task(conn, gid)["status"], "queued")
            self.assertTrue(state.get(conn, "daemon:wake"))
        self.assertEqual(self.client.post("/builds/999/ship").status_code, 404)

    def test_crm_flow_and_build_now(self):
        c = self.client
        r = c.post("/customers", data={"name": "Bolt Bikes", "email": "a@b.co", "rate": "120"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/customers/bolt-bikes")
        c.post("/customers/bolt-bikes/projects", data={"name": "Shop API", "kind": "api-fastapi"})
        c.post("/customers/bolt-bikes/requests", data={"title": "Add a stock endpoint", "project": "shop-api"})
        c.post("/customers/bolt-bikes/time", data={"project": "shop-api", "minutes": "1h30m", "actor": "bolt"})
        c.post("/customers/bolt-bikes/notes", data={"body": "Prefers Friday deploys"})
        c.post("/customers/bolt-bikes/contacts", data={"name": "Sam", "role": "CTO"})
        c.post("/customers/bolt-bikes", data={"company": "Bolt Bikes Ltd", "status": "active"})
        page = self.ok("/customers/bolt-bikes")
        for text in ("Add a stock endpoint", "Prefers Friday deploys", "Sam", "Bolt Bikes Ltd", "1.5h"):
            self.assertIn(text, page)
        c.post("/customers/bolt-bikes/invoices", data={})
        with opendb() as conn:
            inv = crm.list_invoices(conn, customer="bolt-bikes")[0]
            req = crm.list_requests(conn, customer="bolt-bikes")[0]
        self.assertEqual(inv["total_cents"], 18000)
        self.ok(f"/invoices/{inv['number']}")
        c.post(f"/invoices/{inv['number']}/status", data={"status": "sent"})
        r = c.post(f"/requests/{req['uid']}/build", follow_redirects=False)
        tid = int(r.headers["location"].rsplit("/", 1)[1])
        with opendb() as conn:
            goal = db.get_task(conn, tid)
            self.assertEqual(taskq.meta(goal)["kind"], "goal")
            self.assertEqual(crm.get_request(conn, req["uid"])["task_id"], tid)
            self.assertEqual(crm.get_invoice(conn, inv["number"])["status"], "sent")

    def test_customer_agents_panel(self):
        c = self.client
        c.post("/customers", data={"name": "Bolt Bikes"})
        c.post("/customers/bolt-bikes/agents", data={"action": "hire", "name": "Juniper", "kind": "account"})
        c.post("/customers/bolt-bikes/agents", data={"action": "assign", "agent": "forge"})
        self.assertEqual(agents.find_agent("juniper").customers, ["bolt-bikes"])
        self.assertEqual(agents.find_agent("juniper").schedule, "0 9 * * 1-5")
        self.assertEqual(agents.find_agent("forge").customers, ["bolt-bikes"])
        page = self.ok("/customers/bolt-bikes")
        self.assertIn("/agents/juniper", page)
        self.assertIn("for bolt-bikes", self.ok("/agents"))
        c.post("/customers/bolt-bikes/agents", data={"action": "unassign", "agent": "forge"})
        self.assertEqual(agents.find_agent("forge").customers, [])
        c.post("/agents/forge", data={"customers": "bolt-bikes, acme"})
        self.assertEqual(agents.find_agent("forge").customers, ["bolt-bikes", "acme"])

    def test_tasks_agents_pause_pipeline_ideas(self):
        c = self.client
        r = c.post("/tasks", data={"kind": "goal", "title": "CLI that renames photos", "open": "1"},
                   follow_redirects=False)
        gid = int(r.headers["location"].rsplit("/", 1)[1])
        c.post("/tasks", data={"kind": "task", "title": "Write docs", "agent": "herald", "depends_on": str(gid)})
        c.post(f"/tasks/{gid}/bump")
        with opendb() as conn:
            self.assertEqual(db.get_task(conn, gid)["priority"], 10)
            docs = [t for t in db.list_tasks(conn) if t["title"] == "Write docs"][0]
            self.assertEqual(taskq.deps(conn, docs["id"]), [gid])
        c.post(f"/tasks/{docs['id']}/cancel")
        self.assertIn("Write docs", self.ok("/tasks"))

        c.post("/pause")
        self.assertIn("Paused", self.ok("/"))
        with opendb() as conn:
            self.assertTrue(state.paused(conn))
        c.post("/resume")
        with opendb() as conn:
            self.assertFalse(state.paused(conn))

        r = c.post("/agents", data={"name": "Nova", "role": "Data engineer", "specialties": "etl, duckdb"},
                   follow_redirects=False)
        self.assertEqual(r.headers["location"], "/agents/nova")
        c.post("/agents/nova", data={"model": "sonnet", "schedule": "0 9 * * 1-5", "persona": "# Nova\nLoves SQL.",
                                     "specialties": "etl, sql", "budget": "25"})
        a = agents.find_agent("nova")
        self.assertEqual((a.model, a.schedule, a.specialties, a.budget_usd_month), ("sonnet", "0 9 * * 1-5",
                                                                                     ["etl", "sql"], 25.0))
        self.assertIn("Loves SQL", a.persona)
        self.assertEqual(c.post("/agents/nova", data={"schedule": "every tuesday"}).status_code, 400)
        r = c.post("/agents/nova", data={"name": "Nova Prime"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/agents/nova-prime")
        c.post("/agents/nova-prime/icon")
        self.assertIn("<svg", self.client.get("/agents/nova-prime/icon.svg").text)
        r = c.post("/agents/nova-prime/run", data={"title": "Load the CSVs"}, follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/tasks/"))

        cfg = pipeline.load()
        body = {"rounds": 1, "roles": [dict(x, enabled=x["role"] != "security") for x in cfg["roles"]],
                "ship": {"enabled": False, "repo": "Choaterboater/Factory"}, "gates": {"enabled": True}}
        r = c.post("/pipeline", json=body)
        self.assertEqual(r.json(), {"ok": True, "error": None})
        self.assertEqual(pipeline.load()["rounds"], 1)
        self.assertFalse(pipeline.load()["ship"]["enabled"])
        body["roles"][0]["prompt"] = ""
        self.assertEqual(c.post("/pipeline", json=body).status_code, 400)

        c.post("/ideas", data={"text": "Invoice reminder bot"})
        with opendb() as conn:
            iid = state.list_ideas(conn)[0]["id"]
        r = c.post(f"/ideas/{iid}/build", follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/tasks/"))
        self.assertIn("Invoice reminder bot", self.ok("/ideas"))

    def test_ideas_hold_auto_build_and_project(self):
        c = self.client
        (config.projects_dir() / "nes-project" / "nes-cart-jukebox").mkdir(parents=True)
        self.assertIn('value="nes-project/nes-cart-jukebox"', self.ok("/ideas"))
        c.post("/ideas", data={"text": "Play mapper 4 carts", "project": "nes-project/nes-cart-jukebox"})
        with opendb() as conn:
            idea = state.list_ideas(conn)[0]
            self.assertEqual(daemon.idea_target(idea), ("nes-project", "nes-cart-jukebox"))
            self.assertFalse(state.get(conn, "auto_ideas"))
        self.assertIn("adds to nes-project/nes-cart-jukebox", self.ok("/ideas"))

        c.post(f"/ideas/{idea['id']}/hold")
        self.assertIn("on hold", self.ok("/ideas"))
        with opendb() as conn:
            self.assertTrue(daemon._held(state.list_ideas(conn)[0]))
        c.post(f"/ideas/{idea['id']}/release")
        with opendb() as conn:
            self.assertFalse(daemon._held(state.list_ideas(conn)[0]))

        c.post("/ideas/auto", data={"on": "1"})
        with opendb() as conn:
            self.assertTrue(state.get(conn, "auto_ideas"))
        c.post("/ideas/auto", data={"on": "0"})
        with opendb() as conn:
            self.assertFalse(state.get(conn, "auto_ideas"))

    # --- /api/status "needs you" fields for the status light (projects/internal/factory-status-light) ----

    def status(self):
        r = self.client.get("/api/status")
        self.assertEqual(r.status_code, 200, r.text[:800])
        return r.json()

    def test_api_status_github_auth(self):
        self.assertEqual(self.status()["github"], {"ok": None, "checked": None})  # not checked yet
        with opendb() as conn:
            state.put(conn, "github:auth", {"ok": False, "detail": "x", "checked": "2026-12-19T14:30:56+00:00"})
        body = self.status()
        self.assertEqual(body["github"], {"ok": False, "checked": "2026-12-19T14:30:56+00:00"})
        self.assertNotIn("detail", body)
        self.assertNotIn("x", body["github"].values())
        with opendb() as conn:
            state.put(conn, "github:auth", {"ok": True})  # a field missing from the stored value
        self.assertEqual(self.status()["github"], {"ok": True, "checked": None})
        with opendb() as conn:
            state.put(conn, "github:auth", "garbage")
        self.assertEqual(self.status()["github"], {"ok": None, "checked": None})

    def test_api_status_unshipped_count(self):
        self.assertEqual(self.status()["unshipped"], 0)
        with opendb() as conn:
            for branch, status, pr in [("A", "unshipped", None), ("A", "unshipped", None), ("B", "unshipped", None),
                                       ("B", "pass", "https://github.com/x/y/pull/4"), ("C", "unshipped", None),
                                       (None, "unshipped", None)]:
                state.start_build(conn, f"k-{branch}", "goal", branch=branch, status=status, pr_url=pr)
        # A once (#2 replaces #1), B superseded by #4, C, and the null-branch row
        self.assertEqual(self.status()["unshipped"], 3)
        with opendb() as conn:
            state.start_build(conn, "k-none", "goal", branch=None, status="unshipped")
            state.start_build(conn, "k-C", "goal", branch="C", status="running")  # C is being rebuilt
        self.assertEqual(self.status()["unshipped"], 3)  # +1 null-branch row, -1 C

    def test_api_status_unshipped_window_is_newest_20(self):
        with opendb() as conn:
            for i in range(25):
                state.start_build(conn, f"k{i}", "goal", branch=f"b{i}", status="unshipped")
        self.assertEqual(self.status()["unshipped"], 20)  # the same window the daemon reships from

    def test_api_status_unshipped_matches_spec_reference_model(self):
        """Sentinel: random build histories against the counting rule written straight from SPEC.md
        (projects/internal/factory-status-light, "The endpoint"), not from the helper's SQL."""
        import random
        from factory.web.app import unshipped_count

        def reference(rows):  # rows: [(id, branch, status)] in insert order
            window = sorted((r for r in rows if r[2] == "unshipped"), key=lambda r: -r[0])[:20]
            return sum(1 for i, br, _ in window
                       if br is None or not any(j > i and b2 == br for j, b2, _ in rows))

        rnd = random.Random(20261219)
        with opendb() as conn:
            for trial in range(300):
                conn.execute("DELETE FROM builds")
                conn.commit()
                rows = []
                for _ in range(rnd.randrange(0, 35)):
                    br = rnd.choice(["A", "B", "C", "D", None, None])
                    st = rnd.choice(["unshipped", "unshipped", "unshipped", "pass", "failed", "running"])
                    bid = state.start_build(conn, "k", "goal", branch=br, status=st)
                    rows.append((bid, br, st))
                self.assertEqual(unshipped_count(conn), reference(rows), f"trial {trial}: {rows}")
            self.assertEqual(self.status()["unshipped"], reference(rows))  # the endpoint uses the helper

    def test_api_status_shape_matches_status_light_fixture(self):
        import json
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        fixture = json.loads((root / "projects/internal/factory-status-light/tools/tests/fixtures/"
                                     "api_status_blocked.json").read_text(encoding="utf-8"))
        body = self.status()
        self.assertEqual(set(body), set(fixture))
        self.assertEqual(set(body["github"]), set(fixture["github"]))
        self.assertEqual(set(body["board"]), set(fixture["board"]))
        self.assertLessEqual({"version", "paused", "heartbeat", "agents", "board", "limited"}, set(body))
        self.assertIsInstance(body["unshipped"], int)

    def test_event_stream(self):
        with opendb() as conn:
            state.event(conn, "hello from the floor", agent="atlas")
        r = self.client.get("/events?once=1")
        self.assertEqual(r.headers["content-type"].split(";")[0], "text/event-stream")
        self.assertIn("event: log", r.text)
        self.assertIn("hello from the floor", r.text)


if __name__ == "__main__":
    unittest.main()
