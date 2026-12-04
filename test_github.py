import tempfile, unittest
from pathlib import Path
from unittest import mock

import github, loop

TESTS = "FAIL\n1. Criterion 2 fails: search returns nothing\n   $ pytest -k search -> 1 failed\n2. No tests for export"
REVIEW = "# FAIL\n- SQL built with f-strings in db.py:40 (injection)\n  fix: use parameters\n- Secret token in config.py:3"
SEC = "PASS\nNothing exploitable found."


class GithubTest(unittest.TestCase):
    def test_findings_split_items_after_the_verdict(self):
        self.assertEqual(github.findings(TESTS),
                         ["1. Criterion 2 fails: search returns nothing\n   $ pytest -k search -> 1 failed", "2. No tests for export"])
        self.assertEqual(len(github.findings(REVIEW)), 2)
        self.assertEqual(github.findings(SEC), [])  # a clean PASS has no findings
        self.assertEqual(github.title("review", github.findings(REVIEW)[0]), "[review] SQL built with f-strings in db.py:40 (injection)")

    def test_collect_dedupes_by_title_across_rounds(self):
        record = {"attempts": [
            {"role": "builder", "verdict": "done"},
            {"role": "tester", "report": TESTS}, {"role": "reviewer", "report": REVIEW},
            {"role": "tester", "report": "FAIL\n1. Criterion 2 fails: search returns nothing"},  # same finding next round
            {"role": "security", "report": SEC}]}
        got = github.collect(record)
        self.assertEqual([t for _, t, _ in got],
                         ["[tests] Criterion 2 fails: search returns nothing", "[tests] No tests for export",
                          "[review] SQL built with f-strings in db.py:40 (injection)", "[review] Secret token in config.py:3"])

    def test_publish_creates_repo_and_files_one_issue_per_finding(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "apps" / "idea-x").mkdir(parents=True)
        record = {"key": "idea:x", "dir": "apps/idea-x", "attempts": [
            {"role": "tester", "report": TESTS}, {"role": "reviewer", "report": REVIEW}]}
        calls = []
        def exec(args, cwd=None):
            calls.append(args)
            return (False, "") if args[:3] == ["gh", "repo", "view"] else (True, "")  # repo does not exist yet
        with mock.patch.object(loop, "HERE", d):
            status = github.publish(record, {"owner": "me", "private": True}, exec=exec)
        self.assertEqual((status["repo"], status["issues_filed"], status["issues_failed"]), ("me/app-idea-x", 4, 0))
        create = next(c for c in calls if c[:3] == ["gh", "repo", "create"])
        self.assertEqual(create[3:6], ["me/app-idea-x", "--private", "--source"])
        issues = [c for c in calls if c[:3] == ["gh", "issue", "create"]]
        self.assertEqual(len(issues), 4)
        self.assertIn("--repo", issues[0])
        self.assertTrue(issues[0][issues[0].index("--title") + 1].startswith("[tests] "))

    def test_publish_pushes_to_an_existing_repo_and_needs_an_owner(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "apps" / "idea-y").mkdir(parents=True)
        record = {"key": "idea:y", "dir": "apps/idea-y", "attempts": []}
        calls = []
        def exec(args, cwd=None):
            calls.append(args)
            return (True, "")  # repo view succeeds -> already exists
        with mock.patch.object(loop, "HERE", d):
            status = github.publish(record, {"owner": "me"}, exec=exec)
        self.assertNotIn(["gh", "repo", "create"], [c[:3] for c in calls])
        self.assertIn(["git", "push", "origin", "HEAD"], calls)
        self.assertEqual(status["issues_filed"], 0)
        self.assertEqual(github.publish(record, {"owner": ""}), {"skipped": "no owner set"})


if __name__ == "__main__":
    unittest.main()
