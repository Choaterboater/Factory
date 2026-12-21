"""Regression tests for task #53: research.topic() on ideas with a colon in the body, Scout re-researching
the same idea every day, and Atlas promoting an idea it had put on hold."""
import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import os
import shutil
import tempfile
import unittest
from unittest import mock

from factory import agents, daemon, research, state
from factory.engines import FakeEngine


class TopicTest(unittest.TestCase):
    def test_colon_in_idea_body_keeps_the_title(self):
        # was 'year at end owner name': everything before the body's colon was thrown away
        got = research.topic("**Build the spam filter.** reasons for it: a year at the end of the owner name")
        self.assertEqual(got, "spam filter")

    def test_plain_idea_with_colon_keeps_text_before_it(self):
        self.assertEqual(research.topic("Invoice reminder bot: emails overdue customers"),
                         "invoice reminder bot emails overdue customers")

    def test_one_word_prefix_is_stripped(self):
        self.assertEqual(research.topic("idea: weather MCP server"), "weather mcp server")

    def test_repo_key_uses_repo_name(self):
        self.assertEqual(research.topic("repo:nexu-io/opengame"), "opengame")

    def test_markdown_and_backticks_removed(self):
        got = research.topic("Wrap `ffmpeg` in a _tiny_ **CLI**? no: [link](x)")
        self.assertEqual(got, "cli")
        got = research.topic("Wrap `ffmpeg` as a #tiny CLI, fast")
        self.assertNotIn("`", got)
        self.assertNotIn("#", got)
        self.assertEqual(got, "wrap ffmpeg as tiny cli fast")

    def test_never_empty(self):
        self.assertEqual(research.topic("**the app**"), "the app")


class IdeaJobsTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-ideas-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.d = daemon.Daemon(inline=True, engine=FakeEngine(reply=""), job_opts={"scan": lambda: None})
        self.conn = self.d.conn

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def scout(self):
        topics = []
        with mock.patch.object(research, "collect", lambda topic, out, **k: topics.append(topic)), \
                mock.patch.object(daemon.scanner, "load", lambda: {}):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None)
        return topics

    def test_scout_researches_each_idea_once(self):
        state.add_idea(self.conn, "Weather MCP server", source="scout")
        state.add_idea(self.conn, "Invoice reminder bot", source="scout")
        self.assertEqual(self.scout(), ["invoice reminder bot"])  # newest first
        self.assertEqual(self.scout(), ["weather mcp server"])    # next day: the next unresearched idea
        self.assertEqual(self.scout(), [])                        # nothing left: no repeat research
        self.assertTrue(all(daemon._meta(i).get("research") for i in state.list_ideas(self.conn)))

    def test_scout_skips_held_ideas(self):
        state.add_idea(self.conn, "Weather MCP server", source="scout")
        state.add_idea(self.conn, "Held idea", source="scout", atlas={"hold": True})
        self.assertEqual(self.scout(), ["weather mcp server"])

    def test_atlas_skips_held_ideas(self):
        state.put(self.conn, "auto_ideas", True)
        held = state.add_idea(self.conn, "Oldest but held", source="scout", atlas={"hold": True})
        ok = state.add_idea(self.conn, "Weather MCP server", source="scout")
        out = daemon.atlas_job(self.conn, agents.find_agent("atlas"))
        self.assertIn(f"idea {ok} ", out)
        status = {i["id"]: i["status"] for i in state.list_ideas(self.conn)}
        self.assertEqual(status[held], "new")
        self.assertEqual(status[ok], "queued")

    def test_atlas_with_only_held_ideas_does_nothing(self):
        state.put(self.conn, "auto_ideas", True)
        state.add_idea(self.conn, "Held idea", source="scout", atlas={"hold": True})
        self.assertEqual(daemon.atlas_job(self.conn, agents.find_agent("atlas")), "no ideas")



def _entry(spd, spdx, verdict=None, desc="d"):
    e = {"url": f"https://example.test/{spd}", "stars_per_day": spd, "license": spdx, "description": desc}
    if verdict:
        e["licence_check"] = {"verdict": verdict, "category": "ai-excluded", "reason": "MITNC: no Claude",
                              "source": "file", "spdx": spdx}
    return e


class LicenceGateTest(unittest.TestCase):
    """Idea #32: Scout and harvest() act on the registry's licence verdict."""
    REG = {"o/a": _entry(80, "NOASSERTION", "block"), "o/b": _entry(70, "MIT"), "o/c": _entry(60, "MIT"),
           "o/d": _entry(50, "GPL-3.0"), "o/e": _entry(40, "Apache-2.0"), "o/f": _entry(30, ""),
           "o/g": _entry(20, "MIT"), "o/h": _entry(10, "MIT")}

    setUp, tearDown = IdeaJobsTest.setUp, IdeaJobsTest.tearDown

    def run_scout(self, reg):
        topics = []
        with mock.patch.object(research, "collect", lambda topic, out, **k: topics.append(topic)), \
                mock.patch.object(daemon.scanner, "load", lambda: reg):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None)
        return topics

    def licence_events(self):
        return [e["message"] for e in state.events(self.conn, limit=500) if e["kind"] == "licence"]

    def test_c10_scout_worked_example(self):
        old = state.add_idea(self.conn, "Earlier idea about o/c", source="trending", repo="o/c")
        state.update_idea(self.conn, old, status="dismissed")
        self.run_scout(self.REG)
        trending = {daemon._meta(i)["repo"]: i for i in state.list_ideas(self.conn) if i["id"] != old}
        self.assertEqual(sorted(trending), ["o/b", "o/d", "o/e", "o/f", "o/g"])
        skips = [m for m in self.licence_events() if "skipped" in m]
        self.assertEqual(len(skips), 1)
        self.assertIn("o/a", skips[0])
        self.assertTrue(trending["o/d"]["text"].endswith("(licence GPL-3.0: ideas-only, don't copy code)"))
        self.assertTrue(trending["o/f"]["text"].endswith("(licence none: ideas-only, don't copy code)"))
        self.assertNotIn("licence", trending["o/b"]["text"])
        for name, i in trending.items():
            m = daemon._meta(i)
            self.assertEqual(m["url"], self.REG[name]["url"])
            self.assertIn(m["licence"]["verdict"], ("ok", "ideas-only"))
        self.assertEqual(daemon._meta(trending["o/d"])["licence"]["verdict"], "ideas-only")

    def test_c10_scout_does_not_refile_a_repo_with_any_idea(self):
        self.run_scout(self.REG)
        n = len(state.list_ideas(self.conn))
        self.assertEqual(n, 5)  # b, c, d, e, f
        self.run_scout(self.REG)  # next day: b..f are already ideas, so only g and h are new
        repos = [daemon._meta(i)["repo"] for i in state.list_ideas(self.conn)]
        self.assertEqual(sorted(repos), ["o/b", "o/c", "o/d", "o/e", "o/f", "o/g", "o/h"])

    def test_c11_new_block_idea_dismissed_built_and_held_kept(self):
        reg = {"the-shop/mitnc": _entry(5, "NOASSERTION", "block"), "x/built": _entry(4, "NOASSERTION", "block"),
               "x/held": _entry(3, "NOASSERTION", "block"), "wrong-nebula/sculta": _entry(2, "GPL-3.0")}
        bad = state.add_idea(self.conn, "Learn from trending repo the-shop/mitnc", source="trending",
                             repo="the-shop/mitnc")
        built = state.add_idea(self.conn, "Built one", source="trending", repo="x/built")
        state.update_idea(self.conn, built, status="built")
        held = state.add_idea(self.conn, "Held one", source="trending", repo="x/held", atlas={"hold": True})
        keep = state.add_idea(self.conn, "Learn from trending repo wrong-nebula/sculta", source="trending",
                              repo="wrong-nebula/sculta")
        topics = self.run_scout(reg)
        rows = {i["id"]: i for i in state.list_ideas(self.conn)}
        self.assertEqual(rows[bad]["status"], "dismissed")
        self.assertEqual(daemon._meta(rows[bad])["licence"]["verdict"], "block")
        self.assertEqual((rows[built]["status"], rows[held]["status"], rows[keep]["status"]), ("built", "new", "new"))
        self.assertTrue(any(f"#{bad}" in m and "dismissed" in m for m in self.licence_events()))
        self.assertNotIn("mitnc", " ".join(topics))
        self.assertFalse(daemon._meta(rows[bad]).get("research"))

    def test_c11_research_never_picks_a_block_idea(self):
        state.add_idea(self.conn, "Some other idea", source="scout")
        state.add_idea(self.conn, "Blocked idea", source="scout", licence={"verdict": "block"})
        self.assertEqual(self.run_scout({}), ["some other idea"])

    HARVEST_REG = {"the-shop/mitnc": _entry(1, "NOASSERTION", "block"), "wrong-nebula/sculta": _entry(1, "GPL-3.0"),
                   "o/mit": _entry(1, "MIT")}

    def harvest(self, output):
        with mock.patch.object(daemon.scanner, "load", lambda: self.HARVEST_REG):
            return daemon.harvest(self.conn, output, "shell")

    def test_c12_harvest_drops_lines_naming_blocked_repos(self):
        out = self.harvest("SKILL: foo: technique from the-shop/mitnc\nIDEA: clone the-shop/mitnc\n")
        self.assertEqual((out["ideas"], out["skills"]), ([], []))
        self.assertFalse((agents.shared_skills_dir() / "foo").exists())
        self.assertEqual(state.list_ideas(self.conn), [])
        events = self.licence_events()
        self.assertEqual(len(events), 2)
        self.assertTrue(all("the-shop/mitnc" in m and "shell" in m for m in events))

    def test_c12_skill_from_copyleft_repo_gets_licence_line(self):
        self.harvest("SKILL: bar: from wrong-nebula/sculta\n")
        md = (agents.shared_skills_dir() / "bar" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(md.rstrip().endswith("Licence: GPL-3.0 (ideas-only): technique only, never copy code."), md)

    def test_c12_lines_without_registry_repos_behave_as_before(self):
        output = "SKILL: baz: a plain technique\nSKILL: qux: idea from o/mit\nIDEA: a weather MCP server\n"
        out = self.harvest(output)
        self.assertEqual(out["skills"], ["baz", "qux"])
        self.assertEqual(len(out["ideas"]), 1)
        for name, desc in (("baz", "a plain technique"), ("qux", "idea from o/mit")):
            md = (agents.shared_skills_dir() / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertEqual(md, agents.skill_md(name, desc, desc, ["shell"]))
        self.assertEqual(self.licence_events(), [])


if __name__ == "__main__":
    unittest.main()
