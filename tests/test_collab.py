import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import datetime as dt
import os
import shutil
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from factory import agents, collab, daemon, db, live, state, taskq
from factory.engines import ClaudeEngine, CodexEngine, CopilotEngine, FakeEngine, default_order, get_engine
from factory.web.app import create_app

T0 = dt.datetime(2026, 1, 5, 9, 1)


class CollabTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-collab-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.d = daemon.Daemon(inline=True, engine=FakeEngine(output="Hi! Working on it."),
                               job_opts={"scan": lambda: None, "crm_runner": lambda *a, **k: "[]",
                                         "research_get": lambda *a, **k: {}})
        self.conn = self.d.conn

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def replies(self, slug):
        return [m for m in collab.thread(self.conn, slug) if m["sender"] == slug and m["recipient"] == collab.YOU]

    def test_chat_reply_lands_in_thread(self):
        mid, tid = collab.chat(self.conn, "forge", "what are you doing?")
        _, tid2 = collab.chat(self.conn, "forge", "and after that?")
        self.assertEqual(tid, tid2)  # a second message joins the queued turn
        self.assertEqual(db.get_task(self.conn, tid)["priority"], collab.CHAT_PRIORITY)
        self.d.engine = FakeEngine(output="Building the CLI.\n\n## Reflection\n- lesson")
        self.d.tick(now=T0)
        prompt = self.d.engine.calls[-1]["prompt"]
        self.assertIn("what are you doing?", prompt)
        self.assertIn("and after that?", prompt)
        out = self.replies("forge")
        self.assertEqual([m["body"] for m in out], ["Building the CLI."])  # reflection stripped
        self.assertEqual(collab.unread_counts(self.conn), {"forge": 1})
        self.assertEqual(collab.inbox(self.conn, "forge"), [])  # operator messages were consumed
        self.assertTrue(live.rows(out[0]["run_id"]))  # the run left a live transcript

    def test_delegation_round_trip(self):
        self.d.engine = FakeEngine(reply=lambda p, c: "@delegate bolt: write the tests. Use pytest."
                                   if "Delegated by" not in p else "tests written")
        tid = taskq.add(self.conn, "ship it", "ship it", agent="forge", customer="acme")
        self.d.tick(now=T0)
        child = [t for t in db.list_tasks(self.conn) if t.get("parent_id") == tid]
        self.assertEqual(len(child), 1)
        c = child[0]
        self.assertEqual((c["agent"], c["title"]), ("bolt", "write the tests"))
        self.assertEqual(taskq.meta(c)["customer"], "acme")
        self.d.tick(now=T0 + dt.timedelta(minutes=1))
        self.assertEqual(db.get_task(self.conn, c["id"])["status"], "done")
        back = [m for m in collab.inbox(self.conn, "forge") if m["kind"] == "result"]
        self.assertEqual(len(back), 1)
        self.assertIn("tests written", back[0]["body"])

    def test_pipeline_steps_do_not_delegate(self):
        from factory import runner
        eng = FakeEngine(output="@delegate bolt: build tasks 1 and 2")
        sid = taskq.add(self.conn, "planner: a thing", "plan it", agent="atlas", kind="step", role="planner")
        runner.run_agent(self.conn, agents.find_agent("atlas"), "plan it", task_id=sid, engine=eng)
        self.assertEqual([t for t in db.list_tasks(self.conn) if t.get("parent_id") == sid], [])
        prompt = eng.calls[-1]["prompt"]
        self.assertIn("one step of a build pipeline", prompt)
        self.assertNotIn("@delegate <agent>", prompt)

    def test_message_and_unknown_and_depth(self):
        a = agents.find_agent("forge")
        out = collab.dispatch(self.conn, a, "@message bolt: heads up\n@delegate nobody: x")
        self.assertEqual(len(out["messaged"]), 1)
        self.assertEqual(out["skipped"], ["no agent named 'nobody'"])
        self.assertEqual(collab.inbox(self.conn, "bolt")[0]["body"], "heads up")
        deep = taskq.add(self.conn, "deep", "deep", agent="forge", depth=collab.MAX_DEPTH)
        out = collab.dispatch(self.conn, a, "@delegate bolt: more", task_id=deep)
        self.assertEqual(out["delegated"], [])
        self.assertIn("deeper", out["skipped"][0])

    def test_recover_stale_runs(self):
        tid = taskq.add(self.conn, "stuck", "stuck", agent="forge")
        db.update_task(self.conn, tid, status="running")
        rid = db.start_run(self.conn, "claude", agent="forge", model="opus", task_id=tid)
        got = collab.recover(self.conn)
        self.assertEqual((got["runs"], got["requeued"]), (1, [tid]))
        self.assertEqual(db.get_task(self.conn, tid)["status"], "queued")
        self.assertEqual(self.conn.execute("SELECT status FROM runs WHERE id = ?", (rid,)).fetchone()[0], "failed")
        for _ in range(2):
            db.update_task(self.conn, tid, status="running")
            collab.recover(self.conn)
        self.assertEqual(db.get_task(self.conn, tid)["status"], "failed")

    def test_recover_puts_an_interrupted_build_back_on_the_line(self):
        goal = taskq.add(self.conn, "build it", "build it", agent="atlas", kind="goal")
        step = taskq.add(self.conn, "tester: build it", "x", agent="sentinel", kind="step", parent_id=goal)
        for tid in (goal, step):
            db.update_task(self.conn, tid, status="running")
        bid = state.start_build(self.conn, "internal/app", "build it", task_id=goal)
        got = collab.recover(self.conn)
        self.assertEqual((got["requeued"], got["failed"]), ([goal], [step]))
        self.assertEqual(db.get_task(self.conn, goal)["status"], "queued")
        build = state.get_build(self.conn, bid)
        self.assertEqual(build["status"], "error")
        self.assertIn("interrupted", build["error"])


class EffortTest(unittest.TestCase):
    def test_effort_flags(self):
        self.assertEqual(ClaudeEngine().effort_args("high"), ["--effort", "high"])
        self.assertEqual(CopilotEngine().effort_args("low"), ["--reasoning-effort", "low"])
        self.assertEqual(CodexEngine().effort_args("max"), ["-c", "model_reasoning_effort=high"])

    def test_qwen_local_is_opt_in(self):
        e = get_engine("qwen-local")
        self.assertEqual(e.default_model, "local/qwen4-35b-a3b")
        self.assertEqual(e.effort_args("high"), ["--reasoning-effort", "high"])
        self.assertNotIn("qwen-local", default_order())


class ChatWebTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-chatweb-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.client = TestClient(create_app())

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_chat_pages(self):
        r = self.client.post("/agents/forge/chat", data={"text": "hello forge"}, headers={"HX-Request": "true"})
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("hello forge", r.text)
        self.assertIn("dots", r.text)  # typing indicator while the turn is queued
        self.assertEqual(self.client.post("/agents/forge/chat", data={"text": "  "},
                                          headers={"HX-Request": "true"}).status_code, 200)
        page = self.client.get("/agents/forge")
        self.assertEqual(page.status_code, 200, page.text[:800])
        self.assertIn('class="composer"', page.text)
        side = self.client.get("/partials/side-agents?current=forge").text
        self.assertIn("side-agent on", side)
        api = self.client.get("/api/agents/forge/thread").json()["messages"]
        self.assertEqual([m["body"] for m in api], ["hello forge"])
        r = self.client.post("/agents/forge", data={"effort": "high", "model": "opus"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(agents.find_agent("forge").effort, "high")
        tid = self.client.get("/tasks").status_code
        self.assertEqual(tid, 200)


if __name__ == "__main__":
    unittest.main()
