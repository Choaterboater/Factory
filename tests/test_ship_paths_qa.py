"""Sentinel's independent checks of SPEC.md (projects/internal/factory-ship-root-code), written from the spec,
not from the builder's tests. Real git in a temp repo; a fake exec answers `git push` and `gh`."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _home  # noqa: E402,F401  (must precede factory imports: temp FACTORY_HOME)

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from factory import github, pipeline, state

PR = "https://github.com/Choaterboater/Factory/pull/99"
PREFIX = "uncommitted changes outside the project: "
REL = "projects/internal/thing"
WF = ".github/workflows/internal-thing.yml"


class FakeRemote:
    def __init__(self):
        self.calls = []

    def __call__(self, args, cwd=None, timeout=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[:2] == ["git", "push"]:
            return True, ""
        if args[0] == "gh":
            return True, (PR + "\n") if args[1:3] == ["pr", "create"] else ""
        return github.run(args, cwd=cwd)

    def network(self):
        return [c for c in self.calls if c[:2] == ["git", "push"] or c[0] == "gh"]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def put(repo, rel, text):
    f = Path(repo) / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


class QA(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "wt"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        for k, v in (("user.email", "q@example.com"), ("user.name", "q"), ("core.autocrlf", "false")):
            git(self.repo, "config", k, v)
        for rel in ("factory/github.py", "factory/research.py", "tests/test_a.py", "skills/s/SKILL.md",
                    "scripts/x.py", "agents/b/MEMORY.md", "registry.json", "CATALOG.md", "README.md",
                    REL + "/keep.txt"):
            put(self.repo, rel, "base\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.fx = FakeRemote()

    def head_files(self):
        return set(git(self.repo, "show", "--name-only", "--format=", "HEAD").split())

    def ship(self, paths, cfg=None, branch="factory/thing"):
        return github.ship(self.repo, branch, "t", "b", cfg, paths=paths, exec=self.fx)

    def bp(self):
        return github.build_paths(self.repo, REL, WF, exec=self.fx)

    # criterion 4, plus the PR really opened
    def test_fresh_ship_commits_root_files_and_opens_pr(self):
        git(self.repo, "checkout", "-q", "-b", "factory/thing")
        put(self.repo, "factory/github.py", "v2\n")
        put(self.repo, "tests/test_new.py", "new\n")
        put(self.repo, REL + "/x.txt", "x\n")
        put(self.repo, WF, "on: push\n")
        paths = self.bp()
        self.assertEqual(paths, [REL, WF, "factory", "tests"])
        out = self.ship(paths)
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        self.assertEqual(out["pr_url"], PR)
        self.assertEqual(self.head_files(), {"factory/github.py", "tests/test_new.py", REL + "/x.txt", WF})
        self.assertEqual(github.changed(self.repo), [])

    # feature 1: a deletion in a shared dir counts as a change and is committed
    def test_deleted_tracked_file_in_shared_dir_is_shipped(self):
        (self.repo / "skills/s/SKILL.md").unlink()
        put(self.repo, REL + "/x.txt", "x\n")
        paths = self.bp()
        self.assertIn("skills", paths)
        self.assertNotIn("scripts", paths)
        out = self.ship(paths)
        self.assertNotIn("error", out)
        self.assertIn("skills/s/SKILL.md", self.head_files())
        self.assertNotIn("skills/s/SKILL.md", git(self.repo, "ls-files").split())

    # criterion 5: nothing shared changed, no workflow -> only the project folder
    def test_build_paths_project_only_without_workflow(self):
        put(self.repo, REL + "/x.txt", "x\n")
        put(self.repo, "registry.json", "dirty\n")
        put(self.repo, "notes.txt", "n\n")
        self.assertEqual(self.bp(), [REL])

    # criterion 6: only the ROOT runtime files are excluded; a project's own registry.json is still shipped
    def test_project_level_registry_json_is_committed(self):
        put(self.repo, REL + "/registry.json", "{}\n")
        put(self.repo, REL + "/CATALOG.md", "# mine\n")
        put(self.repo, "registry.json", "dirty\n")
        out = self.ship(self.bp())
        self.assertNotIn("error", out)
        got = self.head_files()
        self.assertTrue({REL + "/registry.json", REL + "/CATALOG.md"} <= got)
        self.assertNotIn("registry.json", got)

    # criterion 6 with paths=None (old "add everything" path)
    def test_paths_none_commits_everything_but_runtime_files(self):
        put(self.repo, "README.md", "v2\n")
        put(self.repo, "registry.json", "dirty\n")
        put(self.repo, "CATALOG.md", "dirty\n")
        out = self.ship(None)
        self.assertNotIn("error", out)
        self.assertEqual(self.head_files(), {"README.md"})

    # criteria 7/8: guard lists at most 20 names, exact prefix, no network
    def test_guard_caps_names_at_20_and_touches_no_network(self):
        names = [f"agents/a{i:02d}.md" for i in range(25)]
        for n in names:
            put(self.repo, n, "base\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "more")
        for n in names:
            put(self.repo, n, "v2\n")
        put(self.repo, REL + "/x.txt", "x\n")
        out = self.ship(self.bp())
        self.assertTrue(out["error"].startswith(PREFIX))
        listed = out["error"][len(PREFIX):].split(", ")
        self.assertEqual(len(listed), 20)
        self.assertTrue(set(listed) <= set(names))
        self.assertFalse(out["pushed"])
        self.assertIsNone(out["pr_url"])
        self.assertEqual(self.fx.network(), [])
        self.assertIn(REL + "/x.txt", self.head_files())

    # feature 4: guard runs before the "shipping disabled" check
    def test_guard_runs_before_shipping_disabled(self):
        put(self.repo, REL + "/x.txt", "x\n")
        put(self.repo, "README.md", "v2\n")
        out = self.ship(self.bp(), cfg={"enabled": False})
        self.assertTrue(out.get("error", "").startswith(PREFIX))
        self.assertNotIn("skipped", out)

    # feature 4: guard is off when paths is empty
    def test_no_guard_when_paths_empty(self):
        put(self.repo, "README.md", "v2\n")
        out = self.ship([])
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])

    # criterion 9, the real-world shape (as in this very worktree): local main is stale, origin/main has a
    # daily scan the branch was cut from, and another scan lands after the branch's noisy ship
    def test_reship_against_origin_main_when_local_main_is_stale(self):
        remote = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-q", "origin", "main")
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
        for k, v in (("user.email", "o@example.com"), ("user.name", "o"), ("core.autocrlf", "false")):
            git(other, "config", k, v)

        def scan(n):
            put(other, "registry.json", f"daily scan {n}\n")
            put(other, "CATALOG.md", f"catalog {n}\n")
            git(other, "commit", "-qam", f"daily scan {n}")
            git(other, "push", "-q", "origin", "main")
            git(self.repo, "fetch", "-q", "origin")

        scan(1)  # local main does not get this
        git(self.repo, "checkout", "-q", "-b", "factory/x", "origin/main")
        for rel in ("registry.json", "CATALOG.md", "factory/research.py"):
            put(self.repo, rel, "branch\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "old ship with noise")
        scan(2)
        out = github.ship(self.repo, "factory/x", "t", "b", paths=self.bp(), exec=self.fx)
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        diff = set(git(self.repo, "diff", "--name-only", "origin/main...HEAD").split())
        self.assertEqual(diff, {"factory/research.py"})  # the PR base is origin/main

    # feature 4: a sibling folder whose name starts with the project's is outside the project
    def test_guard_flags_sibling_project_with_shared_prefix(self):
        put(self.repo, "projects/internal/thing-old/a.txt", "base\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "sibling")
        put(self.repo, "projects/internal/thing-old/a.txt", "v2\n")
        put(self.repo, REL + "/x.txt", "x\n")
        out = self.ship(self.bp())
        self.assertTrue(out.get("error", "").startswith(PREFIX))
        self.assertIn("projects/internal/thing-old/a.txt", out["error"])
        self.assertNotIn("projects/internal/thing-old/a.txt", self.head_files())
        self.assertEqual(self.fx.network(), [])

    # criterion 10 variant: reship() stores the guard error and leaves the build unshipped
    def test_reship_with_leftover_stays_unshipped_with_guard_error(self):
        git(self.repo, "checkout", "-q", "-b", "factory/thing")
        put(self.repo, "factory/github.py", "v2\n")
        put(self.repo, "agents/b/MEMORY.md", "dirty\n")
        conn = state.open_db(self.tmp / "f.db")
        self.addCleanup(conn.close)
        bid = state.start_build(conn, "internal/thing", "goal", customer="internal", project="thing",
                                dir=str(self.repo / REL), branch="factory/thing", status="unshipped",
                                error="pr create failed: HTTP 401")
        row = pipeline.reship(conn, bid, cfg={"ship": {}}, exec=self.fx)
        self.assertEqual(row["status"], "unshipped")
        self.assertTrue(row["error"].startswith(PREFIX))
        self.assertIn("agents/b/MEMORY.md", row["error"])
        self.assertFalse(row["pr_url"])
        self.assertEqual(self.fx.network(), [])
        self.assertIn("factory/github.py", self.head_files())  # committed locally, just not pushed

    # criterion 10: second reship after the leftover is cleaned up succeeds
    def test_reship_succeeds_after_leftover_is_cleaned(self):
        git(self.repo, "checkout", "-q", "-b", "factory/thing")
        put(self.repo, "scripts/x.py", "v2\n")
        conn = state.open_db(self.tmp / "g.db")
        self.addCleanup(conn.close)
        bid = state.start_build(conn, "internal/thing", "goal", customer="internal", project="thing",
                                dir=str(self.repo / REL), branch="factory/thing", status="unshipped",
                                error="pr create failed: HTTP 401")
        row = pipeline.reship(conn, bid, cfg={"ship": {}}, exec=self.fx)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["pr_url"], PR)
        self.assertIn("scripts/x.py", self.head_files())


if __name__ == "__main__":
    unittest.main()
