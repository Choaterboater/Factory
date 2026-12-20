import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # lets `python -m unittest tests.test_ship_paths` find _home
import _home  # noqa: E402,F401  (must precede factory imports: temp FACTORY_HOME)

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from factory import github, pipeline, state


class GitButFakeRemote:
    """Runs git for real in the temp repo; pretends to push and to open a PR (gh)."""

    def __init__(self):
        self.calls = []

    def __call__(self, args, cwd=None, timeout=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[:2] == ["git", "push"]:
            return True, ""
        if args[0] == "gh":
            if args[1:3] == ["pr", "create"]:
                return True, "https://github.com/Choaterboater/Factory/pull/7\n"
            return True, ""
        return github.run(args, cwd=cwd)

    def pushed(self):
        return [c for c in self.calls if c[:2] == ["git", "push"]]


def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return p.stdout


def write(repo, rel, text):
    f = Path(repo) / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


PREFIX = "uncommitted changes outside the project: "


class ShipPathsTest(unittest.TestCase):
    REL = "projects/internal/thing"
    WF = ".github/workflows/internal-thing.yml"

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        git(self.repo, "config", "core.autocrlf", "false")
        for rel in ("factory/pipeline.py", "tests/test_x.py", "skills/s/SKILL.md", "scripts/go.ps1",
                    "agents/a/MEMORY.md", "registry.json", "CATALOG.md", "README.md"):
            write(self.repo, rel, "v1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.exec = GitButFakeRemote()

    def ship(self, paths):
        return github.ship(self.repo, "factory/thing", "title", "body", paths=paths, exec=self.exec)

    def committed(self):
        return set(git(self.repo, "show", "--name-only", "--format=", "HEAD").split())

    def test_build_paths_include_changed_factory_dirs(self):
        write(self.repo, self.REL + "/README.md", "app\n")
        write(self.repo, "factory/pipeline.py", "v2\n")      # tracked change
        write(self.repo, "tests/test_new.py", "new\n")        # new file a build adds
        write(self.repo, "registry.json", "v2\n")             # factory bookkeeping
        paths = github.build_paths(self.repo, self.REL, self.WF, exec=self.exec)
        self.assertEqual(paths, [self.REL, "factory", "tests"])  # no workflow file, skills/scripts untouched

    def test_build_paths_without_factory_changes_are_just_the_project(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        write(self.repo, self.WF, "on: push\n")
        self.assertEqual(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec), [self.REL, self.WF])

    def test_factory_changes_are_committed_but_registry_and_catalog_are_not(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        for rel in ("factory/pipeline.py", "skills/s/SKILL.md", "scripts/go.ps1", "registry.json", "CATALOG.md"):
            write(self.repo, rel, "v2\n")
        write(self.repo, "tests/test_new.py", "new\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        self.assertEqual(out["pr_url"], "https://github.com/Choaterboater/Factory/pull/7")
        self.assertEqual(self.committed(), {self.REL + "/a.py", "factory/pipeline.py", "skills/s/SKILL.md",
                                            "scripts/go.ps1", "tests/test_new.py"})
        self.assertEqual(set(github.changed(self.repo, untracked=False)), {"registry.json", "CATALOG.md"})

    def test_leftover_tracked_changes_block_the_push(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        write(self.repo, "factory/pipeline.py", "v2\n")
        out = self.ship([self.REL])  # the old call: project folder only
        self.assertTrue(out["error"].startswith(PREFIX))
        self.assertIn("factory/pipeline.py", out["error"])
        self.assertTrue(out["committed"])
        self.assertFalse(out["pushed"])
        self.assertEqual(self.exec.pushed(), [])
        self.assertIsNone(out["pr_url"])

    def test_other_tracked_changes_outside_shared_dirs_also_block(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        write(self.repo, "agents/a/MEMORY.md", "v2\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertIn("agents/a/MEMORY.md", out.get("error", ""))
        self.assertTrue(out["error"].startswith(PREFIX))
        self.assertEqual(self.exec.pushed(), [])

    def test_untracked_files_and_bookkeeping_alone_do_not_block(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        write(self.repo, "registry.json", "v2\n")
        write(self.repo, "scratch.txt", "junk\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("error", out)
        self.assertEqual(len(self.exec.pushed()), 1)
        self.assertEqual(self.committed(), {self.REL + "/a.py"})

    # --- acceptance criteria 4-11 (SPEC.md of projects/internal/factory-ship-root-code) -----------------

    def branch(self, name="factory/thing"):
        git(self.repo, "checkout", "-q", "-b", name)

    def gh_calls(self):
        return [c for c in self.exec.calls if c[0] == "gh"]

    def test_c04_root_file_change_fresh_ship_commits_factory_tests_and_project(self):
        self.branch()
        write(self.repo, "factory/pipeline.py", "v2\n")
        write(self.repo, "tests/test_new.py", "new\n")
        write(self.repo, self.REL + "/x.txt", "x\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        self.assertTrue({"factory/pipeline.py", "tests/test_new.py", self.REL + "/x.txt"} <= self.committed())

    def test_c05_no_factory_change_gives_exactly_project_and_workflow(self):
        write(self.repo, self.REL + "/x.txt", "x\n")
        write(self.repo, self.WF, "on: push\n")
        paths = github.build_paths(self.repo, self.REL, self.WF, exec=self.exec)
        self.assertEqual(paths, ["projects/internal/thing", ".github/workflows/internal-thing.yml"])
        self.assertFalse(set(paths) & set(github.SHARED_DIRS))

    def test_c06_runtime_files_never_committed_with_paths_or_empty_paths(self):
        for paths in ([self.REL], []):
            with self.subTest(paths=paths):
                write(self.repo, self.REL + "/x.txt", f"{paths}\n")
                write(self.repo, "registry.json", f"dirty {paths}\n")
                write(self.repo, "CATALOG.md", f"dirty {paths}\n")
                out = self.ship(paths)
                self.assertNotIn("error", out)
                self.assertTrue(out["committed"])
                got = self.committed()
                self.assertIn(self.REL + "/x.txt", got)
                self.assertNotIn("registry.json", got)
                self.assertNotIn("CATALOG.md", got)

    def test_c07_pre_staged_file_outside_paths_is_not_committed_and_blocks_push(self):
        write(self.repo, self.REL + "/x.txt", "x\n")
        write(self.repo, "README.md", "v2\n")
        git(self.repo, "add", "README.md")
        out = self.ship([self.REL])
        self.assertNotIn("README.md", self.committed())
        self.assertTrue(out["error"].startswith(PREFIX))
        self.assertIn("README.md", out["error"])
        self.assertFalse(out["pushed"])
        self.assertEqual(self.exec.pushed(), [])
        self.assertEqual(self.gh_calls(), [])

    def test_c08_dirty_tree_guard_on_unstaged_change(self):
        write(self.repo, self.REL + "/x.txt", "x\n")
        write(self.repo, "agents/a/MEMORY.md", "v2\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("agents/a/MEMORY.md", self.committed())
        self.assertTrue(out["error"].startswith(PREFIX))
        self.assertIn("agents/a/MEMORY.md", out["error"])
        self.assertFalse(out["pushed"])
        self.assertEqual(self.exec.pushed(), [])
        self.assertEqual(self.gh_calls(), [])

    def test_c09_reship_of_existing_branch_removes_runtime_noise(self):
        self.branch("factory/x")
        for rel in ("registry.json", "CATALOG.md", "factory/research.py"):
            write(self.repo, rel, "from an earlier ship\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "earlier ship")
        write(self.repo, "registry.json", "rewritten again while the factory ran\n")
        out = github.ship(self.repo, "factory/x", "title", "body",
                          paths=github.build_paths(self.repo, self.REL, self.WF, exec=self.exec), exec=self.exec)
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        diff = set(git(self.repo, "diff", "--name-only", "main...HEAD").split())
        self.assertIn("factory/research.py", diff)
        self.assertNotIn("registry.json", diff)
        self.assertNotIn("CATALOG.md", diff)

    def test_c10_reship_end_to_end_commits_uncommitted_factory_code(self):
        self.branch()
        write(self.repo, "factory/github.py", "v1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "build output")
        write(self.repo, self.REL + "/README.md", "app\n")
        write(self.repo, "factory/github.py", "v2: not committed by the old ship\n")
        conn = state.open_db(self.repo.parent / f"{self.repo.name}.db")
        self.addCleanup(conn.close)
        bid = state.start_build(conn, "internal/thing", "goal", customer="internal", project="thing",
                                dir=str(self.repo / self.REL), branch="factory/thing", status="unshipped",
                                error="pr create failed: HTTP 401")
        self.assertIn("unshipped", pipeline.BUILT)
        row = pipeline.reship(conn, bid, cfg={"ship": {}}, exec=self.exec)
        self.assertIn("factory/github.py", self.committed())
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["pr_url"], "https://github.com/Choaterboater/Factory/pull/7")
        self.assertFalse(row["error"])

    def test_c11_untracked_root_file_neither_blocks_nor_is_committed(self):
        write(self.repo, self.REL + "/x.txt", "x\n")
        write(self.repo, "notes.txt", "scratch\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("error", out)
        self.assertTrue(out["pushed"])
        self.assertNotIn("notes.txt", self.committed())
        self.assertTrue((self.repo / "notes.txt").exists())

    def test_runtime_file_added_by_branch_is_removed_from_the_pr(self):
        git(self.repo, "rm", "-q", "CATALOG.md")
        git(self.repo, "commit", "-q", "-m", "main has no catalog")
        self.branch()
        write(self.repo, "CATALOG.md", "added on the branch\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "noise")
        write(self.repo, self.REL + "/x.txt", "x\n")
        out = self.ship([self.REL])
        self.assertNotIn("error", out)
        self.assertNotIn("CATALOG.md", git(self.repo, "diff", "--name-only", "main...HEAD").split())


if __name__ == "__main__":
    unittest.main()
