"""Tester probes for the trending-idea search words (SPEC.md F1-F3). Not part of CI: run from the repo root with
    python -m pytest -q projects/internal/fix-search-words-learn/tests
They check the F2 rules against an independent reference written from the SPEC text, edge cases the builder's
tests don't cover, and that the daemon prefers meta.repo over the text parse. No network: research.http raises."""
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
import _home  # noqa: E402,F401  (temp FACTORY_HOME before any factory import)

from hypothesis import given, settings, strategies as st  # noqa: E402

from factory import agents, daemon, research, state  # noqa: E402
from factory.engines import FakeEngine  # noqa: E402

SPEC_FILLER = {"you", "re", "is", "it", "its", "are", "be", "we", "our", "own", "us"}
SPEC_UNITS = {"kb", "mb", "gb", "tb"}
SPEC_RE = re.compile(r"^(?i:Learn from trending repo) ([\w.-]+)/([\w.-]+)(?::\s*(.*))?$", re.DOTALL)


def reference(text):
    """F2 rules 1-4, written from SPEC.md only."""
    m = SPEC_RE.match(text.strip())
    if not m:
        return None
    split = lambda s: [w for w in re.split(r"[-_.]", s.lower()) if w]
    name, owner = split(m.group(2))[:5], split(m.group(1))
    kept = []
    for t in re.findall(r"[a-z0-9]+", (m.group(3) or "").lower()):
        if (t in research.STOP or re.fullmatch(r"\d+", t) or t in SPEC_UNITS or len(t) == 1 or t in SPEC_FILLER
                or t in name or t in owner or t in kept):
            continue
        kept.append(t)
    return " ".join(name + kept[:max(0, min(3, 5 - len(name)))])


def no_net(*a, **k):
    raise AssertionError("network call in a test")


class TopicProbes(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(research, "http", no_net)
        p.start()
        self.addCleanup(p.stop)

    def eq(self, text, want):
        self.assertEqual(research.topic(text), want)
        self.assertEqual(reference(text), want)

    def test_owner_word_in_description_dropped(self):
        self.eq("Learn from trending repo wrong-nebula/sculta: nebula wrong engine", "sculta engine")

    def test_name_word_in_description_not_repeated(self):
        self.eq("Learn from trending repo a/sculta: Sculta sculta modeling", "sculta modeling")

    def test_long_name_capped_at_five_no_description_words(self):
        self.eq("Learn from trending repo o/aa-bb-cc-dd-ee-ff-gg: great stuff", "aa bb cc dd ee")

    def test_four_name_words_leave_one_slot(self):
        self.eq("Learn from trending repo o/aa-bb-cc-dd: alpha beta gamma", "aa bb cc dd alpha")

    def test_units_digits_single_letters_dropped_mixed_kept(self):
        self.eq("Learn from trending repo o/x: 12 MB 3.5 GB v 3d web3 x86", "x 3d web3 x86")

    def test_only_junk_description_gives_name(self):
        self.eq("Learn from trending repo o/thing: A 1.2 MB app for you", "thing")

    def test_multiline_description_and_case(self):
        self.eq("  LEARN FROM TRENDING REPO O/Big_Tool.js: Fast\nparser   ", "big tool js fast parser")

    def test_no_space_after_colon(self):
        self.eq("Learn from trending repo o/thing:fast parser", "thing fast parser")

    def test_never_learn_trending_or_owner(self):
        t = research.topic("Learn from trending repo learn-trending/repo-from: learn trending repo from x")
        self.assertEqual(t, "repo from")  # name words only; 'learn'/'trending' are owner words here

    def test_non_trending_falls_through_unchanged(self):
        # text that merely mentions trending repos still takes the generic path
        self.assertIsNone(research.trending_repo("Learn from trending repo a/b extra words"))
        self.assertIsNone(research.trending_repo("We should learn from trending repo a/b: x"))
        self.assertIsNone(research.trending_repo("Learn from trending repo a: b"))

    @settings(max_examples=400, deadline=None)
    @given(owner=st.from_regex(r"[A-Za-z0-9][\w.-]{0,12}", fullmatch=True),
           name=st.from_regex(r"[A-Za-z0-9][\w.-]{0,20}", fullmatch=True),
           desc=st.lists(st.sampled_from(list("abcdefghij XYZ0123.-#'\n:,") +
                                         ["mb ", "you ", "the ", "3d ", "rust ", "ab ", "cd "]),
                         max_size=60).map("".join))
    def test_matches_spec_reference(self, owner, name, desc):
        text = f"Learn from trending repo {owner}/{name}: {desc}".strip()
        want = reference(text)
        if not re.sub(r"[-_.]", "", name.lower()):
            return  # name made only of separators: spec says nothing; checked separately below
        self.assertEqual(research.trending_repo(text), f"{owner}/{name}")
        got = research.topic(text)
        self.assertEqual(got, want)
        self.assertLessEqual(len(got.split()), 5)
        self.assertNotIn("  ", got)

    def test_separator_only_name_does_not_crash(self):
        research.topic("Learn from trending repo o/---: hello world")


class DaemonProbes(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-probe-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.d = daemon.Daemon(inline=True, engine=FakeEngine(reply=""), job_opts={"scan": lambda: None})
        self.conn = self.d.conn

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def run_scout(self, **kw):
        calls = []
        with mock.patch.object(research, "collect", lambda topic, out, **k: calls.append((topic, k))), \
                mock.patch.object(research, "http", no_net), mock.patch.object(daemon.scanner, "load", lambda: {}):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None, **kw)
        return calls

    def test_meta_repo_wins_over_text(self):
        state.add_idea(self.conn, "Learn from trending repo a/old-name: fast parser", source="trending", repo="b/new-name")
        (topic, k), = self.run_scout()
        self.assertEqual(k["repo"], "b/new-name")
        self.assertEqual(topic, "old name fast parser")

    def test_research_get_still_forwarded(self):
        stub = lambda url, data=None, headers=None: []
        state.add_idea(self.conn, "Learn from trending repo a/x: y", source="trending", repo="a/x")
        (_, k), = self.run_scout(research_get=stub)
        self.assertIs(k["get"], stub)
        self.assertEqual(k["repo"], "a/x")
        self.assertEqual(k["days"], 30)

    def test_real_collect_with_stub_get_writes_issues(self):
        """End to end through the real collect(): the daemon's repo reaches github() and the issues URL is hit."""
        urls = []

        def get(url, data=None, headers=None):
            urls.append(url)
            if "/search/" in url:
                return {"items": []}
            if "/issues" in url:
                return [{"title": "crash on load", "html_url": "https://x/1", "comments": 3, "body": "b",
                         "updated_at": "2026-12-18T00:00:00Z", "pull_request": None}]
            return [] if "hn.algolia" not in url else {"hits": []}
        state.add_idea(self.conn, "Learn from trending repo wrong-nebula/sculta: A 1.2 MB pure-Rust 3D modeling",
                       source="trending", repo="wrong-nebula/sculta")
        with mock.patch.object(research, "http", no_net), mock.patch.object(daemon.scanner, "load", lambda: {}), \
                mock.patch.object(research, "SOURCES", ["github"]):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None, research_get=get)
        self.assertTrue(any("/repos/wrong-nebula/sculta/issues" in u for u in urls), urls)
        self.assertTrue(any("sculta+pure+rust+3d" in u or "sculta%20pure%20rust%203d" in u for u in urls), urls)


if __name__ == "__main__":
    unittest.main()
