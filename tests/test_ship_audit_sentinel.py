"""Sentinel's independent acceptance tests for `factory ship-audit` (SPEC: projects/internal/factory-ship-audit).

Written separately from tests/test_ship_audit.py: own throwaway repos, and the recording exec the spec
describes (git push and git fetch answer (False, "blocked in tests") and are never forwarded)."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  (must be first)

from factory import agents, cli, daemon, db, github, pipeline, shipaudit, state, taskq
from factory.engines import FakeEngine

REAL_RUN = github.run
ROOT = Path(__file__).resolve().parents[1]


def _sub(args):
    i = 1
    while i < len(args) and args[i] in ("-C", "-c"):
        i += 2
    return args[i] if i < len(args) else ""


class SpecExec:
    """The recording exec from the SPEC: forwards git, blocks push/fetch, fakes gh."""

    def __init__(self, auth_ok=True):
        self.auth_ok, self.calls, self.forwarded, self.n = auth_ok, [], [], 0

    def __call__(self, args, cwd=None, timeout=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[0] == "gh":
            if args[1:3] == ["auth", "status"]:
                return (True, "Logged in") if self.auth_ok else (False, "HTTP 401: token invalid")
            if args[1:3] == ["pr", "create"]:
                self.n += 1
                return True, f"https://github.com/example/f/pull/{500 + self.n}"
            return True, ""
        if args[0] == "git" and _sub(args) in ("push", "fetch"):
            return False, "blocked in tests"
        self.forwarded.append(args)
        return REAL_RUN(args, cwd=cwd, timeout=timeout or 120)

    def git(self, sub):
        return [c for c in self.calls if c[0] == "git" and _sub(c) == sub]

    def gh(self, *rest):
        return [c for c in self.calls if c[0] == "gh" and c[1:1 + len(rest)] == list(rest)]


def sh(cwd, *args):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise AssertionError(f"git {args}: {p.stdout}{p.stderr}")
    return p.stdout.strip()


def put(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


class SentinelShipAudit(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="sentinel-shipaudit-"))
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": str(self.home)})
        self.env.start()
        sh(self.home, "init", "-q", "-b", "main")
        for k, v in (("user.email", "s@example.invalid"), ("user.name", "s"), ("commit.gpgsign", "false"),
                     ("core.autocrlf", "false")):
            sh(self.home, "config", k, v)
        put(self.home / ".gitignore", "factory.db*\nworktrees/\nlogs/\nagents/\n")
        for name in ("factory/core.py", "lib.txt", "registry.json", "CATALOG.md", "README.md"):
            put(self.home / name, f"{name} v1\n")
        sh(self.home, "add", "-A")
        sh(self.home, "commit", "-q", "-m", "root")
        agents.seed()
        self.conn = state.open_db()
        self.execs = []

    def tearDown(self):
        for e in self.execs:  # criterion 16
            self.assertEqual([c for c in e.forwarded if c[0] == "gh"], [])
            self.assertEqual([c for c in e.forwarded if _sub(c) in ("push", "fetch")], [])
        self.conn.close()
        self.env.stop()
        subprocess.run(["git", "worktree", "prune"], cwd=self.home, capture_output=True)
        shutil.rmtree(self.home, ignore_errors=True)

    def ex(self, auth_ok=True):
        e = SpecExec(auth_ok)
        self.execs.append(e)
        return e

    def move_origin(self, edit, n=1):
        sh(self.home, "switch", "-q", "-c", "o")
        for i in range(n):
            edit(self.home, i)
            sh(self.home, "add", "-A")
            sh(self.home, "commit", "-q", "-m", f"origin {i}")
        sh(self.home, "update-ref", "refs/remotes/origin/main", "HEAD")
        sh(self.home, "switch", "-q", "main")
        sh(self.home, "branch", "-q", "-D", "o")

    def mk(self, name, status="unshipped", commits=1, edit=None, branch=None, **fields):
        branch = branch or f"factory/{name}"
        wt = self.home / "worktrees" / name
        if not wt.exists():
            sh(self.home, "worktree", "add", "-q", "-b", branch, str(wt), "main")
        proj = wt / "projects" / "internal" / name
        for i in range(commits):
            put(proj / f"c{i}-{os.urandom(3).hex()}.txt", "x\n")
            sh(wt, "add", "-A")
            sh(wt, "commit", "-q", "-m", f"{name} {i}")
        if edit:
            edit(wt)
            sh(wt, "add", "-A")
            sh(wt, "commit", "-q", "-m", "edit")
        tid = taskq.add_goal(self.conn, f"goal {name} {os.urandom(3).hex()}")
        db.update_task(self.conn, tid, status="done")
        return state.start_build(self.conn, f"internal-{name}", f"goal {name}", task_id=tid, customer="internal",
                                 project=name, dir=str(proj), branch=branch, status=status, **fields)

    def run_audit(self, auth_ok=True):
        return shipaudit.audit(self.conn, repo=self.home, exec=self.ex(auth_ok))

    @staticmethod
    def row(res, bid):
        return next(r for r in res["rows"] if r["id"] == bid)

    def daemon_signin(self, e):
        d = daemon.Daemon(inline=True, engine=FakeEngine(reply=lambda *a: "ok"),
                          job_opts={"exec": e, "repo": str(self.home), "scan": lambda: None})
        self.addCleanup(d.conn.close)
        state.put(d.conn, "github:auth", {"ok": False, "detail": "401"})
        d.check_github()
        return d

    # ---- criterion 2: every field of the row, exact key set (R4)
    def test_c2_row_fields_and_counts(self):
        bid = self.mk("two", commits=2)
        self.move_origin(lambda h, i: put(h / "new.txt", "n\n"))
        r = self.row(self.run_audit(), bid)
        self.assertEqual(set(r), {"id", "status", "branch", "pr_url", "merged", "kind", "superseded_by", "ahead",
                                  "behind", "merge", "conflicts", "dirty", "same_branch", "problems"})
        self.assertEqual((r["ahead"], r["behind"], r["merge"], r["dirty"], r["problems"], r["kind"]),
                         (2, 1, "clean", [], [], "actionable"))

    # ---- criterion 3: asymmetric counts so a swapped ahead/behind is caught; stale main
    def test_c3_origin_preferred_and_asymmetric(self):
        bid = self.mk("asym", commits=1)
        self.move_origin(lambda h, i: put(h / f"o{i}.txt", "o\n"), n=3)
        res = self.run_audit()
        self.assertEqual(res["base"], "origin/main")
        self.assertEqual((self.row(res, bid)["ahead"], self.row(res, bid)["behind"]), (1, 3))
        self.assertEqual(sh(self.home, "rev-parse", "main"), sh(self.home, "rev-parse", "main"))
        self.assertNotEqual(sh(self.home, "rev-parse", "main"), sh(self.home, "rev-parse", "origin/main"))
        sh(self.home, "update-ref", "-d", "refs/remotes/origin/main")
        res = self.run_audit()
        self.assertEqual(res["base"], "main")
        self.assertEqual((self.row(res, bid)["ahead"], self.row(res, bid)["behind"]), (1, 0))

    def test_c3_no_repo_means_base_none_and_skipped(self):
        bid = self.mk("norepo")
        e = self.ex()
        with mock.patch.object(github, "repo_root", return_value=None):
            res = shipaudit.audit(self.conn, exec=e, auth={"ok": True})
        self.assertIsNone(res["base"])
        r = self.row(res, bid)
        self.assertEqual((r["merge"], r["ahead"], r["behind"]), ("skipped", None, None))
        self.assertTrue(shipaudit.format_report(res).startswith("base: none\n"))

    # ---- criterion 4: conflicts against origin/main specifically, not stale main
    def test_c4_conflict_is_against_origin_main(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "origin edit\n"))
        bid = self.mk("cl", edit=lambda wt: put(wt / "lib.txt", "branch edit\n"))
        r = self.row(self.run_audit(), bid)
        self.assertEqual((r["merge"], r["conflicts"], r["problems"]), ("conflict", ["lib.txt"], ["conflict"]))
        # local main (stale) alone would merge cleanly
        self.assertEqual(subprocess.run(["git", "merge-tree", "--write-tree", "main", "factory/cl"], cwd=self.home,
                                        capture_output=True).returncode, 0)

    def test_c4_modify_delete(self):
        self.move_origin(lambda h, i: (h / "lib.txt").unlink())
        bid = self.mk("md", edit=lambda wt: put(wt / "lib.txt", "changed\n"))
        r = self.row(self.run_audit(), bid)
        self.assertEqual(r["merge"], "conflict")
        self.assertEqual(r["problems"], ["conflict"])

    # ---- criterion 5
    def test_c5_no_branch_and_classifier(self):
        bid = self.mk("ghost")
        state.update_build(self.conn, bid, branch="factory/never-existed")
        r = self.row(self.run_audit(), bid)
        self.assertEqual(r["problems"], ["no-branch"])
        self.assertEqual(r["merge"], "skipped")
        self.assertEqual(shipaudit._classify_merge(False, "merge-tree: nosuch - not something we can merge"),
                         ("error", []))
        self.assertEqual(shipaudit._classify_merge(False, "fatal: x\n" + "a" * 40), ("error", []))
        self.assertEqual(shipaudit._classify_merge(False, "A" * 40 + "\nx"), ("error", []))  # upper-case isn't an oid
        self.assertEqual(shipaudit._classify_merge(False, "c" * 64 + "\np/q.py\n\ninfo"), ("conflict", ["p/q.py"]))

    def test_c5_real_merge_tree_bad_ref_is_error(self):
        ok, out = REAL_RUN(["git", "-C", str(self.home), "merge-tree", "--write-tree", "--name-only", "main", "nosuch"])
        self.assertFalse(ok)
        self.assertEqual(shipaudit._classify_merge(ok, out)[0], "error")

    # ---- criterion 6: prefix boundaries, staged changes, backslashes
    def test_c6_dirty_rules(self):
        bid = self.mk("site")
        wt = self.home / "worktrees" / "site"
        put(wt / "factory" / "core.py", "edited\n")
        put(wt / "README.md", "edited\n")
        sh(wt, "add", "README.md")  # staged but not committed still counts
        put(wt / "registry.json", "{}\n")
        put(wt / "CATALOG.md", "c\n")
        r = self.row(self.run_audit(), bid)
        self.assertEqual(sorted(r["dirty"]), ["README.md", "factory/core.py"])
        self.assertIn("dirty", r["problems"])

    def test_c6_sibling_project_with_shared_prefix_is_dirty(self):
        bid = self.mk("app")
        wt = self.home / "worktrees" / "app"
        put(wt / "projects" / "internal" / "app2" / "a.txt", "a\n")
        put(wt / ".github" / "workflows" / "internal-app2.yml", "on: push\n")
        sh(wt, "add", "-A")
        sh(wt, "commit", "-q", "-m", "sibling")
        put(wt / "projects" / "internal" / "app2" / "a.txt", "b\n")
        put(wt / ".github" / "workflows" / "internal-app2.yml", "on: pr\n")
        r = self.row(self.run_audit(), bid)
        self.assertEqual(sorted(r["dirty"]), [".github/workflows/internal-app2.yml", "projects/internal/app2/a.txt"])

    def test_c6_inside_project_not_dirty(self):
        bid = self.mk("in")
        wt = self.home / "worktrees" / "in"
        f = next((wt / "projects" / "internal" / "in").glob("*.txt"))
        put(f, "changed\n")
        put(wt / "registry.json", "changed\n")
        r = self.row(self.run_audit(), bid)
        self.assertEqual((r["dirty"], r["problems"]), ([], []))

    # ---- criterion 7
    def test_c7_no_worktree_makes_needs_person(self):
        bid = self.mk("lost")
        state.update_build(self.conn, bid, dir=str(self.home / "missing" / "projects" / "internal" / "lost"))
        res = self.run_audit()
        self.assertEqual(self.row(res, bid)["problems"][0], "no-worktree")
        self.assertTrue(res["needs_person"])

    # ---- criterion 8 / R3 ordering
    def test_c8_superseded_rules(self):
        a = self.mk("dup", status="needs-rebase")
        b = self.mk("dup", status="unshipped")
        c = self.mk("dup", status="unshipped")
        e = self.mk("dup", status="error")  # a newer failed build supersedes nothing
        res = self.run_audit()
        self.assertEqual((self.row(res, a)["kind"], self.row(res, a)["superseded_by"]), ("superseded", c))
        self.assertEqual((self.row(res, b)["kind"], self.row(res, b)["superseded_by"]), ("superseded", c))
        self.assertEqual(self.row(res, c)["kind"], "actionable")
        self.assertEqual(self.row(res, a)["same_branch"], [f"#{b} unshipped", f"#{c} unshipped", f"#{e} error"])
        text = shipaudit.format_report(res)
        self.assertIn(f"same-branch=#{b},#{c},#{e} SUPERSEDED by #{c}", text)

    def test_c8_pass_without_pr_is_info(self):
        bid = self.mk("nopr", status="pass")
        r = self.row(self.run_audit(auth_ok=False), bid)
        self.assertEqual((r["kind"], r["problems"]), ("info", []))

    # ---- criterion 9 / R5: duplicate pr_url and conflicting info rows never set needs_person
    def test_c9_info_rows_never_need_a_person(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "o\n"))
        pr = "https://github.com/example/f/pull/19"
        self.mk("m1", status="pass", pr_url=pr, merged=1, edit=lambda wt: put(wt / "lib.txt", "b\n"))
        self.mk("m2", status="pass-with-notes", pr_url=pr)
        res = self.run_audit()
        self.assertFalse(res["needs_person"])
        self.assertTrue(res["rows"])
        self.assertTrue(all(r["problems"] == [] for r in res["rows"]))

    # ---- criterion 10
    def test_c10_signed_out(self):
        self.mk("old", status="pass", pr_url="https://x/pull/1")
        self.assertFalse(self.run_audit(auth_ok=False)["needs_person"])
        self.mk("wait")
        res = self.run_audit(auth_ok=False)
        self.assertTrue(res["needs_person"])
        self.assertEqual(res["auth"]["ok"], False)
        self.assertTrue(self.run_audit(auth_ok=True)["needs_person"] is False)

    # ---- criterion 11: exact line format (R6)
    def test_c11_cli_report_lines(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "o\n"))
        ok = self.mk("fine")
        bad = self.mk("broke", edit=lambda wt: put(wt / "lib.txt", "b\n"))
        e = self.ex()
        out = io.StringIO()
        with mock.patch.object(github, "run", e), redirect_stdout(out):
            code = cli.main(["ship-audit"])
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(code, 1)
        self.assertEqual(lines[0], "base: origin/main")
        self.assertEqual(lines[1], "gh auth: ok")
        self.assertEqual(lines[2], f"#{bad} unshipped factory/broke ahead=2 behind=1 merge=conflict dirty=0 pr=- "
                                   "NEEDS PERSON: conflict")
        self.assertEqual(lines[3], "  conflict: lib.txt")
        self.assertEqual(lines[4], f"#{ok} unshipped factory/fine ahead=1 behind=1 merge=clean dirty=0 pr=- OK")
        self.assertEqual(lines[-1], "needs a person: yes")

    def test_c11_cli_signed_out_line_and_exit(self):
        self.mk("w")
        e = self.ex(auth_ok=False)
        out = io.StringIO()
        with mock.patch.object(github, "run", e), redirect_stdout(out):
            code = cli.main(["ship-audit"])
        self.assertEqual(code, 1)
        self.assertRegex(out.getvalue().splitlines()[1], r"^gh auth: signed out \(.+\)$")

    # ---- criterion 12 / R7: combined reasons, cap, non-blocking problems, limit
    def test_c12_dirty_and_conflict_reason_joined_and_capped(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "o\n"))
        bid = self.mk("both", edit=lambda wt: put(wt / "lib.txt", "b\n"))
        wt = self.home / "worktrees" / "both"
        for i in range(40):
            put(wt / "factory" / f"long_module_name_number_{i:02d}.py", "x\n")
        sh(wt, "add", "factory")  # tracked (staged)
        e = self.ex()
        self.daemon_signin(e)
        b = state.get_build(self.conn, bid)
        self.assertEqual(b["status"], "needs-rebase")
        self.assertTrue(b["error"].startswith("conflicts with origin/main: lib.txt; dirty outside project: factory/"))
        self.assertLessEqual(len(b["error"]), 300)
        self.assertEqual(e.gh("pr", "create"), [])
        self.assertEqual(e.git("push"), [])

    def test_c12_other_problem_is_skipped_with_warning(self):
        bid = self.mk("nob")
        state.update_build(self.conn, bid, branch="factory/missing-ref")
        e = self.ex()
        self.daemon_signin(e)
        b = state.get_build(self.conn, bid)
        self.assertEqual(b["status"], "unshipped")
        self.assertEqual(e.gh("pr", "create"), [])
        warn = [x for x in state.events(self.conn, limit=200) if x["level"] == "warning" and f"#{bid}" in x["message"]]
        self.assertEqual(len(warn), 1, warn)

    def test_c12_signed_in_steady_state_does_nothing(self):
        self.mk("steady")
        e = self.ex()
        d = daemon.Daemon(inline=True, engine=FakeEngine(reply=lambda *a: "ok"),
                          job_opts={"exec": e, "repo": str(self.home), "scan": lambda: None})
        self.addCleanup(d.conn.close)
        state.put(d.conn, "github:auth", {"ok": True})
        d.check_github()
        self.assertEqual(e.gh("pr", "create"), [])
        self.assertEqual(e.git("merge-tree"), [])

    def test_c12_with_spec_exec_push_refused_no_pr(self):
        """With push blocked (spec exec), a clean build is attempted (git commit) but stays unshipped."""
        bid = self.mk("pushless")
        e = self.ex()
        self.daemon_signin(e)
        self.assertTrue(e.git("commit"))
        self.assertEqual(state.get_build(self.conn, bid)["status"], "unshipped")

    # ---- criterion 13 covered in builder tests; here: a cleaned-up dirty build ships on next sign-in
    def test_c13_cleaned_dirty_build_ships_next_time(self):
        bid = self.mk("tidyup")
        wt = self.home / "worktrees" / "tidyup"
        put(wt / "factory" / "core.py", "dirty\n")
        self.daemon_signin(self.ex())
        self.assertEqual(state.get_build(self.conn, bid)["status"], "needs-rebase")
        sh(wt, "checkout", "--", "factory/core.py")

        class PushOK(SpecExec):
            def __call__(s, args, cwd=None, timeout=None):
                if args[0] == "git" and _sub([str(a) for a in args]) == "push":
                    s.calls.append([str(a) for a in args])
                    return True, ""
                return super().__call__(args, cwd, timeout)
        e2 = PushOK()
        self.execs.append(e2)
        self.daemon_signin(e2)
        b = state.get_build(self.conn, bid)
        self.assertEqual(b["status"], "pass")
        self.assertTrue(b["pr_url"])

    # ---- criterion 14: reship without force, both blockers; needs-rebase but clean goes through
    def test_c14_reship_dirty_held_and_clean_needs_rebase_proceeds(self):
        bid = self.mk("rd")
        wt = self.home / "worktrees" / "rd"
        put(wt / "factory" / "core.py", "dirty\n")
        e = self.ex()
        b = pipeline.reship(self.conn, bid, exec=e)
        self.assertEqual(b["status"], "needs-rebase")
        self.assertTrue(b["error"].startswith("dirty outside project: factory/core.py"))
        self.assertEqual((e.git("push"), e.git("commit"), [c for c in e.calls if c[0] == "gh"]), ([], [], []))
        with self.assertRaises(pipeline.PipelineError):
            pipeline.retry(self.conn, bid)
        sh(wt, "checkout", "--", "factory/core.py")
        e2 = self.ex()
        pipeline.reship(self.conn, bid, exec=e2)
        self.assertTrue(e2.git("commit"))  # audit passed, so it reached github.ship
        self.assertTrue(e2.git("merge-tree"))  # and it did audit first

    def test_c14_force_skips_audit(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "o\n"))
        bid = self.mk("f", edit=lambda wt: put(wt / "lib.txt", "b\n"))
        e = self.ex()
        pipeline.reship(self.conn, bid, exec=e, force=True)
        self.assertEqual(e.git("merge-tree"), [])
        self.assertTrue(e.git("commit"))

    def test_c14_cli_ship_force_flag_reaches_reship(self):
        with mock.patch.object(pipeline, "reship", return_value={"id": 7, "pr_url": "u", "status": "pass"}) as m, \
                redirect_stdout(io.StringIO()):
            cli.main(["ship", "7", "--force"])
            cli.main(["ship", "8"])
        self.assertEqual(m.call_args_list[0].kwargs.get("force"), True)
        self.assertEqual(m.call_args_list[1].kwargs.get("force"), False)

    # ---- criterion 15
    def test_c15_built_membership(self):
        self.assertIn("needs-rebase", pipeline.BUILT)
        self.assertNotIn("needs-rebase", pipeline.SHIPPED)

    # ---- audit is read-only (no db writes)
    def test_audit_writes_nothing(self):
        self.move_origin(lambda h, i: put(h / "lib.txt", "o\n"))
        self.mk("ro", edit=lambda wt: put(wt / "lib.txt", "b\n"))
        before = (self.conn.total_changes, [tuple(r) for r in self.conn.execute("SELECT * FROM builds")],
                  self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        self.run_audit()
        after = (self.conn.total_changes, [tuple(r) for r in self.conn.execute("SELECT * FROM builds")],
                 self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        self.assertEqual(before, after)

    # ---- criterion 17: existing tests untouched
    def test_c17_existing_tests_unchanged(self):
        p = subprocess.run(["git", "diff", "--name-only", "--diff-filter=MDR", "origin/main", "--", "tests"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual([x for x in p.stdout.split() if x.strip()], [])

    # ---- criterion 18: CSS colour
    def test_c18_css_rule(self):
        css = (ROOT / "factory" / "web" / "static" / "style.css").read_text(encoding="utf-8")
        rules = [ln for ln in css.splitlines() if ".b-needs-rebase" in ln]
        self.assertEqual(len(rules), 1)
        self.assertIn("color:", rules[0])
        self.assertNotIn("--working", rules[0])

    # ---- criterion 19: real subprocess
    def test_c19_help_subprocess(self):
        env = {**os.environ, "FACTORY_HOME": str(self.home)}
        top = subprocess.run([sys.executable, "-m", "factory", "--help"], cwd=ROOT, capture_output=True, text=True,
                             env=env)
        ship = subprocess.run([sys.executable, "-m", "factory", "ship", "--help"], cwd=ROOT, capture_output=True,
                              text=True, env=env)
        self.assertEqual((top.returncode, ship.returncode), (0, 0))
        self.assertIn("ship-audit", top.stdout)
        self.assertIn("--force", ship.stdout)


if __name__ == "__main__":
    unittest.main()
