import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from factory import github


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
        self.assertIn("error", out)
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
        self.assertEqual(self.exec.pushed(), [])

    def test_untracked_files_and_bookkeeping_alone_do_not_block(self):
        write(self.repo, self.REL + "/a.py", "x\n")
        write(self.repo, "registry.json", "v2\n")
        write(self.repo, "scratch.txt", "junk\n")
        out = self.ship(github.build_paths(self.repo, self.REL, self.WF, exec=self.exec))
        self.assertNotIn("error", out)
        self.assertEqual(len(self.exec.pushed()), 1)
        self.assertEqual(self.committed(), {self.REL + "/a.py"})


if __name__ == "__main__":
    unittest.main()
