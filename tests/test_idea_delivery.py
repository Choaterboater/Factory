import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

# An idea is `built` only once a build of its task has a PR (or is merged); a finished build without one
# makes it `unshipped`. Every test uses a throwaway factory.db, never the live one.
import io
import os
import shutil
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest import mock

from factory import agents, cli, daemon, db, pipeline, state, taskq

from test_pipeline import FakeGit


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-ideas-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()  # goals are assigned to atlas, so the roster must exist
        self.conn = state.open_db(Path(self.home) / "factory.db")

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def task(self, title="a tool"):
        return taskq.add_goal(self.conn, title)

    def build(self, task_id, status, pr_url=None, merged=0, **fields):
        bid = state.start_build(self.conn, "internal/x", "goal", task_id=task_id, customer="internal",
                                project="x", **fields)
        state.update_build(self.conn, bid, status=status, pr_url=pr_url, merged=merged, finished_at=state.now())
        return bid

    def idea(self, text, status="built", task_id=None, **meta):
        iid = state.add_idea(self.conn, text, source="scout", **meta)
        state.update_idea(self.conn, iid, status=status, task_id=task_id)
        return iid

    def status(self, iid):
        return self.conn.execute("SELECT status FROM ideas WHERE id = ?", (iid,)).fetchone()[0]


class DeliveryRuleTest(Base):
    def test_one_shipped_and_one_unshipped_build(self):
        t1, t2 = self.task("shipped tool"), self.task("unshipped tool")
        self.build(t1, "pass", pr_url="https://github.com/o/r/pull/1")
        self.build(t2, "unshipped")
        shipped, unshipped = self.idea("Shipped tool", task_id=t1), self.idea("Unshipped tool", task_id=t2)

        self.assertEqual(state.reconcile_ideas(self.conn), [(unshipped, "built", "unshipped")])
        self.assertEqual(self.status(shipped), "built")
        self.assertEqual(self.status(unshipped), "unshipped")
        self.assertEqual(state.reconcile_ideas(self.conn), [])  # idempotent

    def test_idea_without_builds_is_left_alone(self):
        tid = self.task("legacy")
        iid = self.idea("Legacy idea", task_id=tid)
        self.assertEqual(state.idea_delivery(self.conn, tid), (None, None))
        self.assertEqual(state.idea_delivery(self.conn, None), (None, None))
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        self.assertEqual(self.status(iid), "built")

    def test_error_then_pass_with_pr_is_one_built_result(self):
        tid = self.task()
        self.build(tid, "error")
        good = self.build(tid, "pass", pr_url="https://github.com/o/r/pull/29", merged=1)
        self.assertEqual(state.idea_delivery(self.conn, tid), ("built", good))

    def test_a_pr_on_an_older_build_still_counts(self):
        tid = self.task()
        shipped = self.build(tid, "pass", pr_url="https://github.com/o/r/pull/3")
        self.build(tid, "error")  # a later retry crashed; the PR is still out there
        self.assertEqual(state.idea_delivery(self.conn, tid), ("built", shipped))

    def test_merged_without_pr_url_is_built(self):
        tid = self.task()
        bid = self.build(tid, "pass", merged=1)
        self.assertEqual(state.idea_delivery(self.conn, tid), ("built", bid))

    def test_pass_without_pr_is_unshipped(self):
        tid = self.task()
        self.build(tid, "error")
        bid = self.build(tid, "pass")
        self.assertEqual(state.idea_delivery(self.conn, tid), ("unshipped", bid))
        tid2 = self.task("blank pr")
        bid2 = self.build(tid2, "pass-with-notes", pr_url="  ")
        self.assertEqual(state.idea_delivery(self.conn, tid2), ("unshipped", bid2))

    def test_only_error_or_running_gives_no_status(self):
        tid = self.task()
        bid = self.build(tid, "error")
        self.assertEqual(state.idea_delivery(self.conn, tid), (None, bid))
        iid = self.idea("Broken", task_id=tid)
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        self.assertEqual(self.status(iid), "built")
        tid2 = self.task("running")
        bid2 = state.start_build(self.conn, "internal/x", "goal", task_id=tid2)
        self.assertEqual(state.idea_delivery(self.conn, tid2), (None, bid2))

    def test_unshipped_idea_goes_back_to_built_once_shipped(self):
        tid = self.task()
        bid = self.build(tid, "unshipped")
        iid = self.idea("Later shipped", status="unshipped", task_id=tid)
        state.update_build(self.conn, bid, status="pass", pr_url="https://github.com/o/r/pull/9")
        self.assertEqual(state.reconcile_ideas(self.conn), [(iid, "unshipped", "built")])

    def test_new_queued_and_dismissed_ideas_are_untouched(self):
        tid = self.task()
        self.build(tid, "unshipped")
        ids = {s: self.idea(f"Idea {s}", status=s, task_id=tid) for s in ("new", "queued", "dismissed")}
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        self.assertEqual({s: self.status(i) for s, i in ids.items()}, {s: s for s in ids})

    def test_pipeline_reuses_the_state_status_tuples(self):
        self.assertIs(pipeline.SHIPPED, state.SHIPPED)
        self.assertIs(pipeline.BUILT, state.FINISHED)
        self.assertEqual(state.FINISHED, ("pass", "pass-with-notes", "unshipped"))


class CliTest(Base):
    def run_cli(self, *args):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"FACTORY_DB": str(Path(self.home) / "factory.db")}), redirect_stdout(out):
            cli.main(list(args))
        return out.getvalue()

    def test_reconcile_prints_changes_then_nothing(self):
        t1, t2 = self.task("one"), self.task("two")
        self.build(t1, "pass", pr_url="https://github.com/o/r/pull/1")
        self.build(t2, "unshipped")
        self.idea("One", task_id=t1)
        two = self.idea("Two", task_id=t2)
        first = self.run_cli("ideas", "--reconcile")
        self.assertIn(f"#{two} built -> unshipped", first)
        self.assertTrue(first.strip().endswith("1 ideas changed"))
        self.assertEqual(self.run_cli("ideas", "--reconcile").strip(), "0 ideas changed")
        self.assertIn("unshipped", self.run_cli("ideas", "--status", "unshipped"))


class WritePathTest(Base):
    def job(self, iid, tid):
        """A Job with only what finish() reads; the CRM step is skipped like an internal job's."""
        job = pipeline.Job.__new__(pipeline.Job)
        job.conn, job.goal_id, job.meta, job.attempts = self.conn, tid, {"idea": iid}, []
        job.goal = {"title": "a tool"}
        job.build_id = state.start_build(self.conn, "internal/x", "goal", task_id=tid)
        job.crm_finish = lambda *a: None
        return job

    def finish(self, status, shipped=None):
        tid = self.task()
        iid = self.idea(f"Idea {status} {shipped}", status="queued", task_id=tid)
        self.job(iid, tid).finish(status, shipped=shipped)
        return self.status(iid)

    def test_finish_writes_the_delivery_status(self):
        self.assertEqual(self.finish("pass", {"error": "HTTP 401"}), "unshipped")
        self.assertEqual(self.finish("pass", {"pr_url": "https://example/pr/1"}), "built")
        self.assertEqual(self.finish("fail"), "queued")

    def reship_setup(self):
        wt = Path(self.home) / "wt"
        projdir = wt / "projects" / "internal" / "x"
        projdir.mkdir(parents=True)
        tid = self.task()
        bid = self.build(tid, "unshipped", dir=str(projdir), branch="factory/internal-x")
        iid = self.idea("Reshipped idea", status="unshipped", task_id=tid)
        return bid, iid

    def test_reship_success_marks_the_idea_built(self):
        bid, iid = self.reship_setup()
        out = pipeline.reship(self.conn, bid, cfg={"ship": {}}, exec=FakeGit())
        self.assertTrue(out["pr_url"])
        self.assertEqual(self.status(iid), "built")

    def test_reship_failure_leaves_the_idea_unshipped(self):
        bid, iid = self.reship_setup()
        out = pipeline.reship(self.conn, bid, cfg={"ship": {}}, exec=FakeGit(fail=[("gh", "pr")]))
        self.assertEqual(out["status"], "unshipped")
        self.assertEqual(self.status(iid), "unshipped")


class AtlasPickerTest(Base):
    def test_unshipped_ideas_are_never_picked_up_as_new(self):
        state.put(self.conn, "auto_ideas", True)
        tid = self.task()
        self.build(tid, "unshipped")
        db.update_task(self.conn, tid, status="done")
        iid = self.idea("Waiting for a PR", status="unshipped", task_id=tid)
        before = self.conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        self.assertEqual(daemon.atlas_job(self.conn, agents.find_agent("atlas")), "no ideas")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], before)
        self.assertEqual(self.status(iid), "unshipped")
        self.assertEqual(state.list_ideas(self.conn, status="new"), [])


class DashboardTest(Base):
    def test_ideas_page_shows_unshipped_with_a_ship_link(self):
        from fastapi.testclient import TestClient
        from factory.web.app import create_app
        t1, t2 = self.task("built one"), self.task("unshipped one")
        self.build(t1, "pass", pr_url="https://github.com/o/r/pull/1")
        built = self.idea("Zebra built idea", task_id=t1)  # filed first: built ideas used to sort above
        bid = self.build(t2, "unshipped")
        self.idea("Yak unshipped idea", status="unshipped", task_id=t2)
        self.idea("Xylophone held idea", status="new", atlas={"hold": True})
        self.assertTrue(built)
        with mock.patch.dict(os.environ, {"FACTORY_DB": str(Path(self.home) / "factory.db")}):
            r = TestClient(create_app()).get("/ideas")
        self.assertEqual(r.status_code, 200, r.text[:800])
        html = r.text
        self.assertIn("b-unshipped", html)
        self.assertIn(f'href="/builds/{bid}"', html)
        self.assertLess(html.index("Xylophone held idea"), html.index("Yak unshipped idea"))
        self.assertLess(html.index("Yak unshipped idea"), html.index("Zebra built idea"))
        held_row = html[html.index("Xylophone held idea"):html.index("Yak unshipped idea")]
        self.assertIn("b-hold", held_row)
        self.assertNotIn("b-unshipped", held_row)

    def test_css_gives_hold_its_own_colour(self):
        css = (Path(pipeline.__file__).parent / "web" / "static" / "style.css").read_text(encoding="utf-8")
        rules = {line.split("{")[0].strip(): line.split("{")[1] for line in css.splitlines() if "{" in line}
        hold = rules[".b-hold"]
        unshipped = next(body for sel, body in rules.items() if ".b-unshipped" in sel)
        self.assertNotEqual(hold, unshipped)


if __name__ == "__main__":
    unittest.main()
