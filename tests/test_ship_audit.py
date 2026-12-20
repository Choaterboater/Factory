import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  (must be first: temp FACTORY_HOME)
from fastapi.testclient import TestClient

from factory import agents, cli, daemon, db, github, pipeline, shipaudit, state, taskq
from factory.engines import FakeEngine

REAL_RUN = github.run
AUTH_401 = "github.com\n  X Failed to log in to github.com account x (keyring)\n  - The token in keyring is invalid."


def _git_sub(args):
    """The git subcommand in a git argv, skipping -C <dir> and -c <key=value>."""
    i = 1
    while i < len(args) and args[i] in ("-C", "-c"):
        i += 2
    return args[i] if i < len(args) else ""


class Recorder:
    """exec(args, cwd, timeout) for tests: records every call, forwards local git to github.run, fakes gh, and
    never forwards git push or git fetch (push answers as if it worked, fetch is refused)."""

    def __init__(self, auth_ok=True):
        self.auth_ok = auth_ok
        self.calls, self.forwarded, self.prs = [], [], 0

    def __call__(self, args, cwd=None, timeout=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[0] == "gh":
            if args[1:3] == ["auth", "status"]:
                return (True, "Logged in to github.com") if self.auth_ok else (False, AUTH_401)
            if args[1:3] == ["pr", "create"]:
                self.prs += 1
                return True, f"https://github.com/example/factory/pull/{900 + self.prs}"
            return True, ""
        if args[0] == "git" and _git_sub(args) == "fetch":
            return False, "blocked in tests"
        if args[0] == "git" and _git_sub(args) == "push":
            return True, ""
        self.forwarded.append(args)
        return REAL_RUN(args, cwd=cwd, timeout=timeout or 120)

    def ran(self, *prefix):
        return [c for c in self.calls if c[:len(prefix)] == list(prefix)]

    def ran_git(self, sub):
        return [c for c in self.calls if c[0] == "git" and _git_sub(c) == sub]


def git(cwd, *args):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if p.returncode:
        raise AssertionError(f"git {' '.join(args)}: {p.stdout}{p.stderr}")
    return p.stdout.strip()


def write(path: Path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class ShipAuditTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="factory-shipaudit-"))
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": str(self.home)})
        self.env.start()
        git(self.home, "init", "-q", "-b", "main")
        for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false"),
                     ("core.autocrlf", "false")):
            git(self.home, "config", k, v)
        write(self.home / ".gitignore", "factory.db*\nworktrees/\nlogs/\nagents/\n")
        for name, text in (("factory/x.py", "x = 1\n"), ("shared.txt", "base\n"), ("gone.txt", "keep\n"),
                           ("registry.json", "{}\n"), ("CATALOG.md", "# catalog\n")):
            write(self.home / name, text)
        git(self.home, "add", "-A")
        git(self.home, "commit", "-q", "-m", "start")
        agents.seed()
        self.conn = state.open_db()
        self.recs = []

    def tearDown(self):
        for rec in self.recs:  # criterion 16: nothing reached gh, git push or git fetch
            self.assertFalse([c for c in rec.forwarded if c[0] == "gh"])
            self.assertFalse([c for c in rec.forwarded if _git_sub(c) in ("push", "fetch")])
        self.conn.close()
        self.env.stop()
        subprocess.run(["git", "worktree", "prune"], cwd=self.home, capture_output=True, check=False)
        shutil.rmtree(self.home, ignore_errors=True)

    # -- helpers
    def rec(self, auth_ok=True):
        r = Recorder(auth_ok)
        self.recs.append(r)
        return r

    def origin(self, change):
        """Move origin/main one commit past main (main itself stays where it is). change(home) edits files."""
        git(self.home, "switch", "-q", "-c", "tmp-origin")
        change(self.home)
        git(self.home, "add", "-A")
        git(self.home, "commit", "-q", "-m", "origin moved")
        git(self.home, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.home, "switch", "-q", "main")
        git(self.home, "branch", "-q", "-D", "tmp-origin")

    def build(self, name, status="unshipped", commits=1, change=None, branch=None, start="main", **fields):
        """A worktree on factory/<branch or name> with `commits` commits inside its project, plus a builds row."""
        branch = branch or f"factory/{name}"
        wt = self.home / "worktrees" / name
        if not wt.exists():
            git(self.home, "worktree", "add", "-q", "-b", branch, str(wt), start)
        proj = wt / "projects" / "internal" / name
        for i in range(commits):
            write(proj / f"f{i}.txt", f"{name} {i} {len(self.conn.execute('SELECT id FROM builds').fetchall())}\n")
            git(wt, "add", "-A")
            git(wt, "commit", "-q", "-m", f"{name} {i}")
        if change:
            change(wt)
            git(wt, "add", "-A")
            git(wt, "commit", "-q", "-m", f"{name} change")
        tid = taskq.add_goal(self.conn, f"goal {name}")
        db.update_task(self.conn, tid, status="done")
        return state.start_build(self.conn, f"internal-{name}", f"goal {name}", task_id=tid, customer="internal",
                                 project=name, dir=str(proj), branch=branch, status=status, **fields)

    def row(self, result, bid):
        return next(r for r in result["rows"] if r["id"] == bid)

    def audit(self, auth_ok=True):
        r = self.rec(auth_ok)
        return shipaudit.audit(self.conn, repo=self.home, exec=r), r

    @staticmethod
    def conflicting(home):
        write(home / "shared.txt", "edited\n")

    def daemon(self, rec):
        d = daemon.Daemon(inline=True, engine=FakeEngine(reply=lambda *a: "ok"),
                          job_opts={"exec": rec, "repo": str(self.home), "scan": lambda: None})
        self.addCleanup(d.conn.close)
        return d

    def sign_in(self, d):
        state.put(d.conn, "github:auth", {"ok": False, "detail": "401"})
        return d.check_github()

    # -- criteria 2, 3
    def test_clean_branch_ahead_and_behind_origin_main(self):
        bid = self.build("clean", commits=2)
        self.origin(lambda h: write(h / "other.txt", "new\n"))
        result, rec = self.audit()
        self.assertEqual(result["base"], "origin/main")
        r = self.row(result, bid)
        self.assertEqual((r["ahead"], r["behind"], r["merge"], r["dirty"], r["problems"], r["kind"]),
                         (2, 1, "clean", [], [], "actionable"))
        self.assertFalse(result["needs_person"])
        self.assertFalse(rec.ran_git("fetch"))

    def test_base_is_main_without_origin_main(self):
        bid = self.build("plain", commits=1)
        result, _ = self.audit()
        self.assertEqual(result["base"], "main")
        self.assertEqual((self.row(result, bid)["ahead"], self.row(result, bid)["behind"]), (1, 0))

    def test_stale_local_main_counts_behind_against_origin(self):
        bid = self.build("stale", commits=1)
        self.origin(lambda h: write(h / "a.txt", "1\n"))
        result, _ = self.audit()
        self.assertEqual(result["base"], "origin/main")
        self.assertEqual(self.row(result, bid)["behind"], 1)
        self.assertEqual(git(self.home, "rev-list", "--count", "main..origin/main"), "1")  # local main is stale

    # -- criterion 4
    def test_same_line_conflict(self):
        self.origin(lambda h: write(h / "shared.txt", "from main\n"))
        bid = self.build("clash", change=self.conflicting)
        result, _ = self.audit()
        r = self.row(result, bid)
        self.assertEqual((r["merge"], r["conflicts"], r["problems"]), ("conflict", ["shared.txt"], ["conflict"]))
        self.assertTrue(result["needs_person"])

    def test_modify_delete_conflict(self):
        self.origin(lambda h: (h / "gone.txt").unlink())
        bid = self.build("moddel", change=lambda wt: write(wt / "gone.txt", "changed\n"))
        r = self.row(self.audit()[0], bid)
        self.assertEqual(r["merge"], "conflict")
        self.assertIn("conflict", r["problems"])

    # -- criterion 5
    def test_missing_branch_is_no_branch_never_conflict(self):
        bid = self.build("nobranch")
        state.update_build(self.conn, bid, branch="factory/does-not-exist")
        r = self.row(self.audit()[0], bid)
        self.assertIn("no-branch", r["problems"])
        self.assertNotIn("conflict", r["problems"])
        self.assertEqual(r["merge"], "skipped")

    def test_classify_merge_and_ahead_behind_parsers(self):
        self.assertEqual(shipaudit._classify_merge(False, "merge-tree: nosuch - not something we can merge"),
                         ("error", []))
        oid = "a" * 40
        self.assertEqual(shipaudit._classify_merge(False, f"{oid}\nx.py\ny.py\n\nAuto-merging x.py\nCONFLICT"),
                         ("conflict", ["x.py", "y.py"]))
        self.assertEqual(shipaudit._classify_merge(False, f"{'b' * 64}\n\nCONFLICT (modify/delete)"), ("conflict", []))
        self.assertEqual(shipaudit._classify_merge(True, oid), ("clean", []))
        self.assertEqual(shipaudit._classify_merge(True, ""), ("clean", []))  # criterion 17: FakeGit's (True, "")
        self.assertEqual(shipaudit._ahead_behind("1\t2"), (2, 1))
        self.assertEqual(shipaudit._ahead_behind(""), (None, None))
        self.assertEqual(shipaudit._ahead_behind("fatal: bad revision"), (None, None))

    def test_fake_git_that_answers_ok_to_everything_reads_as_clean(self):
        bid = self.build("fake")
        def fake(args, cwd=None, timeout=None):
            return True, ""

        r = self.row(shipaudit.audit(self.conn, repo=self.home, exec=fake, auth={"ok": True}), bid)
        self.assertEqual((r["ahead"], r["behind"], r["merge"], r["dirty"], r["problems"]), (None, None, "clean", [], []))
        self.assertIn("ahead=? behind=?", shipaudit.format_report(
            shipaudit.audit(self.conn, repo=self.home, exec=fake, auth={"ok": True})))

    # -- criteria 6, 7
    def test_dirty_outside_project(self):
        bid = self.build("dirty")
        write(self.home / "worktrees" / "dirty" / "factory" / "x.py", "x = 2\n")
        r = self.row(self.audit()[0], bid)
        self.assertEqual(r["dirty"], ["factory/x.py"])
        self.assertIn("dirty", r["problems"])

    def test_changes_inside_project_workflow_and_never_commit_are_not_dirty(self):
        bid = self.build("tidy", change=lambda wt: write(wt / ".github" / "workflows" / "internal-tidy.yml", "on: push\n"))
        wt = self.home / "worktrees" / "tidy"
        write(wt / "projects" / "internal" / "tidy" / "f0.txt", "edited\n")
        write(wt / ".github" / "workflows" / "internal-tidy.yml", "on: pull_request\n")
        write(wt / "registry.json", '{"a": 1}\n')
        write(wt / "CATALOG.md", "# changed\n")
        write(wt / "untracked.py", "print(1)\n")  # untracked files are out of scope
        self.assertEqual(github.NEVER_COMMIT, ("registry.json", "CATALOG.md"))
        r = self.row(self.audit()[0], bid)
        self.assertEqual((r["dirty"], r["problems"]), ([], []))

    def test_missing_dir_is_no_worktree(self):
        bid = self.build("gone")
        state.update_build(self.conn, bid, dir=str(self.home / "nowhere" / "projects" / "internal" / "gone"))
        r = self.row(self.audit()[0], bid)
        self.assertIn("no-worktree", r["problems"])
        self.assertEqual(r["dirty"], [])

    # -- criterion 8
    def test_same_branch_superseded_and_older_merged_build(self):
        old = self.build("dup", status="unshipped")
        new = self.build("dup", status="unshipped")
        result, _ = self.audit()
        self.assertEqual((self.row(result, old)["kind"], self.row(result, old)["superseded_by"]), ("superseded", new))
        self.assertEqual(self.row(result, new)["kind"], "actionable")
        self.assertEqual(self.row(result, old)["same_branch"], [f"#{new} unshipped"])
        self.assertEqual(self.row(result, new)["same_branch"], [f"#{old} unshipped"])
        self.assertEqual(self.row(result, old)["problems"], [])

        merged = self.build("redo", status="pass", pr_url="https://github.com/example/factory/pull/7", merged=1)
        failed = self.build("redo", status="error")
        later = self.build("redo", status="unshipped")
        result, _ = self.audit()
        self.assertEqual(self.row(result, later)["kind"], "actionable")
        self.assertEqual(self.row(result, later)["same_branch"], [f"#{merged} pass", f"#{failed} error"])
        self.assertNotIn(failed, [r["id"] for r in result["rows"]])  # error builds get no row of their own
        self.assertEqual([r["id"] for r in result["rows"]], sorted((r["id"] for r in result["rows"]), reverse=True))

    # -- criteria 9, 10
    def test_merged_conflicting_build_is_info_only(self):
        self.origin(lambda h: write(h / "shared.txt", "from main\n"))
        bid = self.build("merged", status="pass", change=self.conflicting,
                         pr_url="https://github.com/example/factory/pull/19", merged=1)
        result, _ = self.audit()
        r = self.row(result, bid)
        self.assertEqual((r["kind"], r["merge"], r["problems"], r["merged"]), ("info", "conflict", [], True))
        self.assertFalse(result["needs_person"])
        self.assertIn("INFO", shipaudit.format_report(result))

    def test_needs_person_when_signed_out_with_waiting_builds(self):
        self.build("shipped", status="pass", pr_url="https://github.com/example/factory/pull/3")
        result, _ = self.audit(auth_ok=False)
        self.assertFalse(result["needs_person"])  # nothing waiting
        self.assertFalse(result["auth"]["ok"])
        self.build("waiting")
        result, _ = self.audit(auth_ok=False)
        self.assertTrue(result["needs_person"])
        self.assertIn("gh auth: signed out (", shipaudit.format_report(result))

    # -- criterion 11
    def run_cli(self, *args):
        rec = self.rec()
        out = io.StringIO()
        with mock.patch.object(github, "run", rec), redirect_stdout(out):
            code = cli.main(["ship-audit", *args])
        return code, out.getvalue()

    def test_cli_exit_codes_text_and_json(self):
        self.origin(lambda h: write(h / "other.txt", "new\n"))
        clean = self.build("ok")
        code, text = self.run_cli()
        self.assertEqual(code, 0, text)
        self.assertIn("base: origin/main", text)
        self.assertIn(f"#{clean} unshipped factory/ok ahead=1 behind=1 merge=clean dirty=0 pr=- OK", text)
        self.assertTrue(text.rstrip().endswith("needs a person: no"))

        self.origin(lambda h: write(h / "shared.txt", "from main\n"))
        bad = self.build("bad", change=self.conflicting)
        code, text = self.run_cli()
        self.assertEqual(code, 1, text)
        self.assertIn(f"#{bad} ", text)
        self.assertIn("NEEDS PERSON: conflict", text)
        self.assertIn("  conflict: shared.txt", text)
        self.assertIn("needs a person: yes", text)
        code, text = self.run_cli("--json")
        data = json.loads(text)
        self.assertEqual(code, 1)
        self.assertEqual(set(data), {"base", "auth", "rows", "needs_person"})
        self.assertTrue(data["needs_person"])

    # -- criteria 12, 13, 15
    def test_sign_in_ships_clean_and_holds_dirty_or_conflicting(self):
        self.origin(lambda h: write(h / "shared.txt", "from main\n"))
        clean = self.build("good")
        clash = self.build("clash", change=self.conflicting)
        dirty = self.build("messy")
        write(self.home / "worktrees" / "messy" / "factory" / "x.py", "x = 3\n")
        idea = state.add_idea(self.conn, "an idea that became the clash build")
        state.update_idea(self.conn, idea, status="built")

        rec = self.rec()
        d = self.daemon(rec)
        self.assertTrue(self.sign_in(d)["ok"])
        got = {b: state.get_build(self.conn, b) for b in (clean, clash, dirty)}
        self.assertEqual(got[clean]["status"], "pass")
        self.assertTrue(got[clean]["pr_url"])
        self.assertEqual(got[clash]["status"], "needs-rebase")
        self.assertTrue(got[clash]["error"].startswith("conflicts with origin/main: shared.txt"), got[clash]["error"])
        self.assertEqual(got[dirty]["status"], "needs-rebase")
        self.assertTrue(got[dirty]["error"].startswith("dirty outside project: factory/x.py"), got[dirty]["error"])
        creates = rec.ran("gh", "pr", "create")
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0][creates[0].index("--head") + 1], "factory/good")
        warnings = [e["message"] for e in state.events(self.conn, limit=500)
                    if e["kind"] == "ship" and e["level"] == "warning"]
        for b in (clash, dirty):
            self.assertEqual(len([m for m in warnings if f"#{b} " in m]), 1, warnings)
        # criterion 15: held back, but still built
        self.assertIn("needs-rebase", pipeline.BUILT)
        self.assertEqual(db.get_task(self.conn, got[clash]["task_id"])["status"], "done")
        self.assertEqual(self.conn.execute("SELECT status FROM ideas WHERE id=?", (idea,)).fetchone()[0], "built")

        # criterion 13: rebase the conflicting branch; the next sign-in ships it
        wt = self.home / "worktrees" / "clash"
        git(wt, "reset", "-q", "--hard", "origin/main")
        write(wt / "projects" / "internal" / "clash" / "f0.txt", "rebased\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "rebased")
        rec2 = self.rec()
        d.job_opts["exec"] = rec2
        self.sign_in(d)
        again = state.get_build(self.conn, clash)
        self.assertEqual(again["status"], "pass")
        self.assertTrue(again["pr_url"])
        self.assertEqual(state.get_build(self.conn, dirty)["status"], "needs-rebase")
        self.assertEqual([c[c.index("--head") + 1] for c in rec2.ran("gh", "pr", "create")], ["factory/clash"])

    def test_superseded_builds_are_not_reshipped(self):
        self.build("twice")
        newer = self.build("twice")
        rec = self.rec()
        self.sign_in(self.daemon(rec))
        self.assertEqual(len(rec.ran("gh", "pr", "create")), 1)
        self.assertEqual(state.get_build(self.conn, newer)["status"], "pass")

    # -- criterion 14
    def test_reship_audits_unless_forced(self):
        self.origin(lambda h: write(h / "shared.txt", "from main\n"))
        bid = self.build("held", change=self.conflicting)
        rec = self.rec()
        b = pipeline.reship(self.conn, bid, exec=rec)
        self.assertEqual(b["status"], "needs-rebase")
        self.assertIn("conflicts with origin/main", b["error"])
        self.assertFalse(rec.ran_git("push"))
        self.assertFalse([c for c in rec.calls if c[0] == "gh"])
        self.assertFalse(rec.ran_git("commit"))
        with self.assertRaises(pipeline.PipelineError):
            pipeline.retry(self.conn, bid)

        forced = self.rec()
        b = pipeline.reship(self.conn, bid, exec=forced, force=True)
        self.assertTrue(forced.ran_git("commit"))
        self.assertEqual(b["status"], "pass")
        self.assertTrue(b["pr_url"])

    # -- criterion 18
    def test_build_page_shows_needs_rebase(self):
        from factory.web.app import create_app
        bid = self.build("page")
        state.update_build(self.conn, bid, status="needs-rebase", error="conflicts with origin/main: shared.txt")
        page = TestClient(create_app()).get(f"/builds/{bid}")
        self.assertEqual(page.status_code, 200, page.text[:500])
        self.assertIn("needs-rebase", page.text)
        self.assertIn("conflicts with origin/main: shared.txt", page.text)
        self.assertIn(f"/builds/{bid}/ship", page.text)
        css = (Path(pipeline.__file__).parent / "web" / "static" / "style.css").read_text(encoding="utf-8")
        rule = next(ln for ln in css.splitlines() if ".b-needs-rebase" in ln)
        self.assertNotIn("var(--working)", rule)

    # -- criterion 19
    def test_help_lists_ship_audit_and_force(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["--help"])
        self.assertIn("ship-audit", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["ship", "--help"])
        self.assertIn("--force", out.getvalue())


if __name__ == "__main__":
    unittest.main()
