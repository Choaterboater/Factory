"""Regression tests for task #53 and the trending-idea search words: research.topic() on ideas with a colon in the body, Scout re-researching
the same idea every day, Atlas promoting an idea it had put on hold, and "Learn from trending repo" ideas
searched with junk words and without the repo's own issues."""
import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import os
import shutil
import tempfile
import unittest
from unittest import mock

from factory import agents, daemon, research, state
from factory.engines import FakeEngine


LIVE = {  # idea texts copied from factory.db, with the query each should give
    24: (("Learn from trending repo wrong-nebula/sculta: A 1.2 MB pure-Rust 3D modeling engine for AI agents, an "
          "independent alternative to headless Blender: B-rep modeling, CLI, and MCP server"), "sculta pure rust 3d"),
    23: (("Learn from trending repo morluto/rea: Reverse engineer anything, Reimagine everything. RE anything from app "
          "behavior down to native binaries. Discord: https://discord.gg/reatools"), "rea reverse engineer anything"),
    18: (("Learn from trending repo walidboulanouar/freefall: The #1 open-source alternative to OpenAI Skydive. Talk, "
          "it clicks. Voice + screen agent for macOS that works with any model."), "freefall open source alternative"),
    11: (("Learn from trending repo 51bodila/all-uncensored-ai: Your own uncensored AI on your computer or phone. One "
          "command checks your device, picks the best ranked model, installs and tunes it in Ollama. Fre"),
         "all uncensored ai computer phone"),
    5: ("Learn from trending repo RitOnchain/awesome-claude-trading: Curated list of awesome Claude trading resources.",
        "awesome claude trading curated list"),
    1: ("Learn from trending repo tiann/iDroid: Open an app. You're in iOS.", "idroid open ios"),
}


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

    # trending ideas: was 'learn trending wrong nebula sculta 1', which matched nothing on any source
    def check_live(self, n):
        text, want = LIVE[n]
        self.assertEqual(research.topic(text), want)

    def test_trending_idea_24(self):
        self.check_live(24)

    def test_trending_idea_23(self):
        self.check_live(23)

    def test_trending_idea_18(self):
        self.check_live(18)

    def test_trending_idea_11(self):
        self.check_live(11)

    def test_trending_idea_5(self):
        self.check_live(5)

    def test_trending_idea_1(self):
        self.check_live(1)

    def test_trending_query_shape(self):
        for n, (text, _) in LIVE.items():
            with self.subTest(idea=n):
                owner, name = research.trending_repo(text).split("/")
                words = research.topic(text).split()
                self.assertEqual(words[0], name.lower().replace("_", "-").replace(".", "-").split("-")[0])
                self.assertLessEqual(len(words), 5)
                owner_words = set(owner.lower().replace("_", "-").replace(".", "-").split("-"))
                for w in words:
                    self.assertNotIn(w, {"learn", "trending", "repo", "from"})
                    self.assertFalse(w.isdigit(), w)
                    if w in owner_words:
                        self.assertIn(w, name.lower(), w)

    def test_trending_without_description(self):
        self.assertEqual(research.topic("Learn from trending repo owner/my-tool:"), "my tool")
        self.assertEqual(research.topic("Learn from trending repo owner/my-tool"), "my tool")

    def test_trending_repo_parse(self):
        self.assertEqual(research.trending_repo(LIVE[24][0]), "wrong-nebula/sculta")
        self.assertEqual(research.trending_repo("Learn from trending repo owner/my-tool:"), "owner/my-tool")
        self.assertEqual(research.trending_repo("Learn from trending repo owner/my-tool"), "owner/my-tool")
        self.assertEqual(research.trending_repo("  learn FROM trending repo a.b/c_d: x\ny"), "a.b/c_d")
        for text in ("Weather MCP server", "repo:nexu-io/opengame", "**Build the spam filter.** reasons: x", "", None):
            self.assertIsNone(research.trending_repo(text), text)


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="factory-collect-")
        self.urls = []

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    def stub(self, url, data=None, headers=None):
        self.urls.append(url)
        return {"items": []} if "/search/" in url else []

    def collect(self, **k):
        with mock.patch.object(research, "http", side_effect=AssertionError("no network in tests")):
            return research.collect("sculta", self.out, sources=["github"], get=self.stub, **k)

    def test_repo_issues_are_requested(self):
        self.assertEqual(self.collect(repo="wrong-nebula/sculta"), {"github": "0 items"})
        self.assertTrue(any("/repos/wrong-nebula/sculta/issues" in u for u in self.urls), self.urls)

    def test_no_repo_no_issues(self):
        self.assertEqual(self.collect(), {"github": "0 items"})
        self.assertTrue(self.urls)
        self.assertFalse(any("/issues" in u for u in self.urls), self.urls)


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

    def scout(self, repos=None):
        """Run Scout's job with research.collect mocked; returns the topics, and fills `repos` with the repo= kwargs."""
        topics = []

        def collect(topic, out, **k):
            topics.append(topic)
            if repos is not None:
                repos.append(k.get("repo"))
        with mock.patch.object(research, "collect", collect), mock.patch.object(daemon.scanner, "load", lambda: {}):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None)
        return topics

    def test_scout_passes_trending_repo_from_meta(self):
        state.add_idea(self.conn, LIVE[24][0], source="trending", repo="wrong-nebula/sculta")
        repos = []
        self.assertEqual(self.scout(repos), ["sculta pure rust 3d"])
        self.assertEqual(repos, ["wrong-nebula/sculta"])

    def test_scout_parses_repo_from_text_without_meta(self):
        state.add_idea(self.conn, "Learn from trending repo tiann/iDroid: Open an app. You're in iOS.", source="trending")
        repos = []
        self.assertEqual(self.scout(repos), ["idroid open ios"])
        self.assertEqual(repos, ["tiann/iDroid"])

    def test_scout_plain_idea_has_no_repo(self):
        state.add_idea(self.conn, "Weather MCP server", source="scout")
        repos = []
        self.assertEqual(self.scout(repos), ["weather mcp server"])
        self.assertEqual(repos, [None])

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
