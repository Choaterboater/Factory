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


if __name__ == "__main__":
    unittest.main()
