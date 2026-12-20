import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

# Sentinel's QA tests for "mark ideas built, not shipped" (SPEC.md criteria 3-12), written from the spec
# text, separately from the builder's tests. Every test uses a throwaway factory.db.
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory import agents, daemon, db, pipeline, state, taskq

from test_pipeline import FakeGit

try:
    from hypothesis import given, settings, HealthCheck, strategies as st
except ImportError:  # CI installs only .[dev]; the model test is skipped there
    given = None


def reference(builds):
    """SPEC.md rules 1-4, written from the spec text. builds: list of (id, status, pr_url, merged)."""
    if not builds:
        return None, None
    with_pr = [b for b in builds if (b[2] or "").strip() or b[3] == 1]
    if with_pr:
        return "built", max(b[0] for b in with_pr)
    latest = max(builds, key=lambda b: b[0])
    return ("unshipped" if latest[1] in ("pass", "pass-with-notes", "unshipped") else None), latest[0]


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-qa-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.db = Path(self.home) / "factory.db"
        self.conn = state.open_db(self.db)

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def task(self, title="tool"):
        return taskq.add_goal(self.conn, title)

    def build(self, tid, status, pr_url=None, merged=0, **kw):
        bid = state.start_build(self.conn, "internal/x", "g", task_id=tid, customer="internal", project="x", **kw)
        state.update_build(self.conn, bid, status=status, pr_url=pr_url, merged=merged)
        return bid

    n = 0

    def idea(self, text, status="built", task_id=None, **meta):
        Base.n += 1  # add_idea skips duplicate text, so make every text unique
        iid = state.add_idea(self.conn, f"{text} [{Base.n}]", source="scout", **meta)
        assert iid, text
        state.update_idea(self.conn, iid, status=status, task_id=task_id)
        return iid

    def status(self, iid):
        return self.conn.execute("SELECT status FROM ideas WHERE id = ?", (iid,)).fetchone()[0]


class Criterion3To7(Base):
    def test_c3_one_shipped_one_unshipped(self):
        t1, t2 = self.task("a"), self.task("b")
        self.build(t1, "pass", pr_url="https://github.com/o/r/pull/7")
        self.build(t2, "unshipped")
        i1, i2 = self.idea("A", task_id=t1), self.idea("B", task_id=t2)
        self.assertEqual(state.reconcile_ideas(self.conn), [(i2, "built", "unshipped")])
        self.assertEqual((self.status(i1), self.status(i2)), ("built", "unshipped"))
        self.assertEqual(state.reconcile_ideas(self.conn), [])  # c6

    def test_c4_no_builds_stays_built(self):
        tid = self.task()
        iid = self.idea("legacy", task_id=tid)
        self.assertEqual(state.idea_delivery(self.conn, tid), (None, None))
        state.reconcile_ideas(self.conn)
        self.assertEqual(self.status(iid), "built")
        iid2 = self.idea("no task at all")  # task_id NULL
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        self.assertEqual(self.status(iid2), "built")

    def test_c5_cases(self):
        t = self.task()
        self.build(t, "error")
        good = self.build(t, "pass", pr_url="https://github.com/o/r/pull/29")
        self.assertEqual(state.idea_delivery(self.conn, t), ("built", good))
        t = self.task()
        m = self.build(t, "pass", merged=1)
        self.assertEqual(state.idea_delivery(self.conn, t), ("built", m))
        t = self.task()
        self.build(t, "unshipped")
        p = self.build(t, "pass")
        self.assertEqual(state.idea_delivery(self.conn, t), ("unshipped", p))
        t = self.task()
        e = self.build(t, "error")
        self.assertEqual(state.idea_delivery(self.conn, t)[0], None)
        self.assertEqual(state.idea_delivery(self.conn, t), (None, e))

    def test_c5_highest_of_several_pr_builds(self):
        t = self.task()
        self.build(t, "pass", pr_url="https://x/1")
        b2 = self.build(t, "pass-with-notes", pr_url="https://x/2")
        self.build(t, "fail")
        self.assertEqual(state.idea_delivery(self.conn, t), ("built", b2))

    def test_c7_new_queued_dismissed_untouched(self):
        t = self.task()
        self.build(t, "unshipped")
        ids = {s: self.idea(s, status=s, task_id=t) for s in ("new", "queued", "dismissed")}
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        for s, i in ids.items():
            self.assertEqual(self.status(i), s)

    def test_unshipped_with_later_error_build_stays_unshipped(self):
        t = self.task()
        self.build(t, "unshipped")
        self.build(t, "error")
        iid = self.idea("x", status="unshipped", task_id=t)
        self.assertEqual(state.reconcile_ideas(self.conn), [])
        self.assertEqual(self.status(iid), "unshipped")


@unittest.skipIf(given is None, "hypothesis not installed")
class ReferenceModel(Base):
    """Random build histories: idea_delivery() must equal the spec's rules; reconcile is idempotent."""

    if given is not None:
        statuses = st.sampled_from(["running", "pass", "pass-with-notes", "unshipped", "fail", "error"])
        build_st = st.tuples(statuses, st.sampled_from([None, "", "  ", "https://x/pr/1"]), st.sampled_from([0, 1]))

        @settings(max_examples=300, deadline=None, suppress_health_check=list(HealthCheck))
        @given(histories=st.lists(st.lists(build_st, max_size=4), min_size=1, max_size=4),
               idea_statuses=st.lists(st.sampled_from(["new", "queued", "built", "unshipped", "dismissed"]),
                                      min_size=4, max_size=4))
        def test_matches_reference(self, histories, idea_statuses):
            with self.conn:
                for t in ("ideas", "builds"):
                    self.conn.execute(f"DELETE FROM {t}")
            expected_ideas = {}
            for h, istat in zip(histories, idea_statuses):
                tid = self.task()
                rows = [(self.build(tid, s, pr_url=p, merged=m), s, p, m) for s, p, m in h]
                self.assertEqual(state.idea_delivery(self.conn, tid), reference(rows))
                iid = self.idea("i", status=istat, task_id=tid)
                want, _ = reference(rows)
                expected_ideas[iid] = (want if istat in ("built", "unshipped") and want else istat, istat)
            changes = state.reconcile_ideas(self.conn)
            self.assertEqual(sorted(changes), sorted((i, old, new) for i, (new, old) in expected_ideas.items()
                                                     if new != old))
            for iid, (new, _) in expected_ideas.items():
                self.assertEqual(self.status(iid), new)
            self.assertEqual(state.reconcile_ideas(self.conn), [])


class Criterion8And9(Base):
    def reship_setup(self, idea_status="unshipped"):
        projdir = Path(self.home) / "wt" / "projects" / "internal" / "x"
        projdir.mkdir(parents=True, exist_ok=True)
        t = self.task()
        bid = self.build(t, "unshipped", dir=str(projdir), branch="factory/internal-x")
        return bid, self.idea("r", status=idea_status, task_id=t), t

    def test_c8_reship_success_and_failure(self):
        bid, iid, t = self.reship_setup()
        other = self.idea("queued sibling", status="queued", task_id=t)
        out = pipeline.reship(self.conn, bid, cfg={"ship": {}}, exec=FakeGit())
        self.assertTrue(out["pr_url"])
        self.assertEqual(self.status(iid), "built")
        self.assertEqual(self.status(other), "queued")  # only built/unshipped ideas are moved

    def test_c8_reship_error_stays_unshipped(self):
        bid, iid, _ = self.reship_setup()
        pipeline.reship(self.conn, bid, cfg={"ship": {}}, exec=FakeGit(fail=[("git", "push")]))
        self.assertEqual(self.status(iid), "unshipped")
        bid2, iid2, _ = self.reship_setup()
        pipeline.reship(self.conn, bid2, cfg={"ship": {}}, exec=FakeGit(fail=[("gh", "pr")]))
        self.assertEqual(self.status(iid2), "unshipped")

    def finish(self, status, shipped=None):
        t = self.task()
        iid = self.idea("f", status="queued", task_id=t)
        job = pipeline.Job.__new__(pipeline.Job)
        job.conn, job.goal_id, job.meta, job.attempts = self.conn, t, {"idea": iid}, []
        job.goal = {"title": "t"}
        job.build_id = state.start_build(self.conn, "internal/x", "g", task_id=t)
        job.crm_finish = lambda *a: None
        job.finish(status, shipped=shipped)
        return self.status(iid)

    def test_c9_finish(self):
        self.assertEqual(self.finish("pass", {"error": "HTTP 401"}), "unshipped")
        self.assertEqual(self.finish("pass-with-notes", {"error": "HTTP 401"}), "unshipped")
        self.assertEqual(self.finish("pass", {"skipped": "ship off"}), "unshipped")
        self.assertEqual(self.finish("pass", {"pr_url": "https://example/pr/1"}), "built")
        self.assertEqual(self.finish("fail"), "queued")
        self.assertEqual(self.finish("error"), "queued")

    def test_c15_old_write_path_gone(self):
        src = Path(pipeline.__file__).read_text(encoding="utf-8")
        self.assertNotIn('status="built" if status in BUILT', src)


class Criterion10(Base):
    def test_atlas_and_scout_skip_unshipped(self):
        state.put(self.conn, "auto_ideas", True)
        t = self.task()
        self.build(t, "unshipped")
        db.update_task(self.conn, t, status="done")
        iid = self.idea("waiting", status="unshipped", task_id=t)
        self.assertEqual(daemon.atlas_job(self.conn, agents.find_agent("atlas")), "no ideas")
        # Scout's research picker (daemon.py:388) reads only "new" ideas too
        calls = []
        daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None,
                         research_get=lambda *a, **k: calls.append(a))
        self.assertEqual(calls, [])
        self.assertNotIn("research", daemon._meta(state.list_ideas(self.conn, status="unshipped")[0]))
        self.assertEqual(self.status(iid), "unshipped")


class Criterion11And12(Base):
    def get(self):
        from fastapi.testclient import TestClient
        from factory.web.app import create_app
        with mock.patch.dict(os.environ, {"FACTORY_DB": str(self.db)}):
            return TestClient(create_app()).get("/ideas")

    def test_c11_unshipped_before_a_newer_built_idea(self):
        # The built idea is filed LAST, so the old order (-id among handled ideas) would list it first.
        t2 = self.task("u")
        bid = self.build(t2, "unshipped")
        self.idea("Alpha unshipped idea", status="unshipped", task_id=t2)
        self.idea("Gamma queued idea", status="queued")
        t1 = self.task("b")
        built_bid = self.build(t1, "pass", pr_url="https://x/pr/1")
        self.idea("Beta built idea", task_id=t1)
        self.idea("Delta new idea", status="new")
        self.idea("Epsilon held idea", status="new", atlas={"hold": True})
        r = self.get()
        self.assertEqual(r.status_code, 200, r.text[:500])
        h = r.text
        self.assertIn("b-unshipped", h)
        self.assertIn(f'href="/builds/{bid}"', h)
        self.assertIn(f'href="/builds/{built_bid}"', h)
        order = [h.index(s) for s in ("Delta new idea", "Epsilon held idea", "Alpha unshipped idea",
                                      "Beta built idea")]
        self.assertEqual(order, sorted(order))
        self.assertLess(h.index("Alpha unshipped idea"), h.index("Gamma queued idea"))
        held = h[h.index("Epsilon held idea"):h.index("Alpha unshipped idea")]
        self.assertIn("b-hold", held)
        self.assertNotIn("b-unshipped", held)
        unshipped_row = h[h.index("Alpha unshipped idea"):h.index("Beta built idea")]
        self.assertIn(f'href="/builds/{bid}"', unshipped_row)

    def test_c12_css(self):
        css = (Path(pipeline.__file__).parent / "web" / "static" / "style.css").read_text(encoding="utf-8")
        hold = [l for l in css.splitlines() if ".b-hold" in l]
        unsh = [l for l in css.splitlines() if ".b-unshipped" in l]
        self.assertEqual(len(hold), 1)
        self.assertEqual(len(unsh), 1)
        body = lambda l: l.split("{", 1)[1].strip()
        self.assertNotEqual(body(hold[0]), body(unsh[0]))
        colour = lambda l: [d.strip() for d in body(l).split(";") if d.strip().startswith("color")]
        self.assertNotEqual(colour(hold[0]), colour(unsh[0]))


class Criterion14(unittest.TestCase):
    def test_skill_text(self):
        p = Path(pipeline.__file__).parents[1] / "skills" / "idea-queue-reconcile" / "SKILL.md"
        text = p.read_text(encoding="utf-8")
        self.assertNotIn("Set each idea that a done task covers to `built`", text)
        for word in ("unshipped", "pr_url", "merged", "factory ideas --reconcile", "hold", "ismiss"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
