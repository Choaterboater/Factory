import _home  # noqa: F401  (must be first: temp FACTORY_HOME)

import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory import agents, crm, daemon, db, learning, pipeline, runner, state, taskq, usage
from factory.engines import FakeEngine


class FakeGit:
    """Stands in for git/gh: records every command; gh pr create answers with a PR URL. Commands that
    start with one of `fail` are refused the way a signed-out gh refuses them."""

    def __init__(self, fail=()):
        self.calls = []
        self.fail = [list(f) for f in fail]

    def __call__(self, args, cwd=None, timeout=None):
        args = [str(a) for a in args]
        self.calls.append(args)
        if any(args[:len(f)] == f for f in self.fail):
            return False, "HTTP 401: Bad credentials\nThe token in keyring is invalid."
        if args[:3] == ["gh", "pr", "create"]:
            return True, "https://github.com/Choaterboater/Factory/pull/4242\n"
        return True, ""

    def ran(self, *prefix):
        return [c for c in self.calls if c[:len(prefix)] == list(prefix)]


def worker(review_fails=0):
    """A FakeEngine reply that plays every role: writes the role's report into cwd."""
    seen = {"review": 0}

    def reply(prompt, cwd):
        cwd = Path(cwd)
        if "Plan this job and write SPEC.md" in prompt:
            (cwd / "SPEC.md").write_text("# Weather MCP\n1. get_weather(city) returns a forecast\n", encoding="utf-8")
        elif "Build what SPEC.md describes" in prompt:
            (cwd / "weather.py").write_text("def get_weather(city):\n    return f'sunny in {city}'\n", encoding="utf-8")
        elif "Write TESTS.md" in prompt:
            (cwd / "TESTS.md").write_text("PASS\n\n1. get_weather works\n", encoding="utf-8")
        elif "Write REVIEW.md" in prompt:
            seen["review"] += 1
            bad = seen["review"] <= review_fails
            (cwd / "REVIEW.md").write_text("FAIL\n\n1. weather.py:1 no input check\n" if bad else "PASS\n",
                                           encoding="utf-8")
        elif "fix every problem" in prompt:
            (cwd / "FIXES.md").write_text("Added input checks\n", encoding="utf-8")
        elif "Make README.md accurate" in prompt:
            (cwd / "README.md").write_text("# Weather MCP\nRun it with python -m weather\n", encoding="utf-8")
        return ("Did the work.\n\n## Reflection\n- Scaffold first, then fill in the tool functions\n"
                "- Keep MCP tools small and typed\n")
    return reply


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-pipe-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.conn = state.open_db()
        self.roster = agents.list_agents()
        self.git = FakeGit()
        self.gates = []

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def gate(self, cmd, cwd, env, timeout):
        self.gates.append(cmd)
        return 0, f"ran {cmd}"

    def run_goal(self, gid, reply, **kw):
        self.engine = FakeEngine(reply=reply)
        return pipeline.run_job(self.conn, gid, engine=self.engine, exec=self.git, gate_runner=self.gate,
                                roster=self.roster, repo=self.home, research_get=lambda *a, **k: {}, **kw)

    def prompts(self, marker):
        return [c["prompt"] for c in self.engine.calls if marker in c["prompt"]]

    def test_customer_request_to_pull_request(self):
        crm.add_customer(self.conn, "Acme Corp", slug="acme", status="active")
        req = crm.add_request(self.conn, "acme", "MCP server that returns the weather")
        goals = daemon.intake(self.conn)
        self.assertEqual(len(goals), 1)
        self.assertEqual(crm.get_request(self.conn, req["id"])["status"], "planned")
        goal = db.get_task(self.conn, goals[0])
        self.assertEqual(taskq.meta(goal)["kind"], "goal")

        build = self.run_goal(goals[0], worker())

        self.assertEqual(build["status"], "pass", build.get("error"))
        self.assertEqual(build["kind"], "mcp-python")
        self.assertEqual(build["pr_url"], "https://github.com/Choaterboater/Factory/pull/4242")
        proj = Path(build["dir"])
        self.assertEqual(proj.relative_to(self.home).parts[-3:], ("projects", "acme", "mcp-weather"))
        self.assertTrue((proj / ".factory" / "project.json").exists())  # scaffolded from the template
        self.assertTrue((proj / "weather.py").exists())
        wf = Path(self.home, "worktrees", "acme-mcp-weather", ".github", "workflows", "acme-mcp-weather.yml")
        self.assertTrue(wf.exists())
        self.assertTrue((proj / "GATES.md").read_text(encoding="utf-8").startswith("PASS"))
        self.assertTrue(self.gates)
        roles = [a["role"] for a in build["attempts"]]
        self.assertEqual(roles, ["planner", "builder", "gates", "tester", "reviewer", "shipper"])
        by_role = {a["role"]: a["agent"] for a in build["attempts"]}
        self.assertEqual(by_role["planner"], "atlas")
        self.assertEqual(by_role["builder"], "relay")  # the MCP specialist
        self.assertEqual(by_role["reviewer"], "sentinel")
        self.assertEqual(by_role["shipper"], "herald")
        # Herald: commit, push, PR into Choaterboater/Factory with auto-merge
        create = self.git.ran("gh", "pr", "create")[0]
        self.assertIn("Choaterboater/Factory", create)
        self.assertTrue(self.git.ran("gh", "pr", "merge"))
        self.assertIn("projects/acme/mcp-weather", self.git.ran("git", "add")[0])
        pr = json.loads((proj / ".factory" / "pr.json").read_text(encoding="utf-8"))
        self.assertIn("acme", pr["body"])
        # Ledger: delivered, agent time logged, PR noted
        self.assertEqual(crm.get_request(self.conn, req["id"])["status"], "delivered")
        minutes = self.conn.execute("SELECT COUNT(*) FROM crm_time_entries").fetchone()[0]
        self.assertGreater(minutes, 0)
        self.assertEqual(db.get_task(self.conn, goals[0])["status"], "done")
        self.assertEqual(len(taskq.children(self.conn, goals[0])), 5)
        # learning: lessons in memory and scorecards
        relay = agents.find_agent("relay")
        self.assertIn("Keep MCP tools small", relay.memory)
        card = learning.scorecard(self.conn, "relay")
        self.assertEqual(card["runs"], 1)
        self.assertEqual(card["gate_pass_rate"], 1.0)

    def test_review_fail_goes_to_patch_then_passes(self):
        gid = taskq.add_goal(self.conn, "Small FastAPI api that returns the time")
        build = self.run_goal(gid, worker(review_fails=1))
        self.assertEqual(build["status"], "pass", build.get("error"))
        self.assertEqual(build["rounds"], 1)
        roles = [a["role"] for a in build["attempts"]]
        self.assertIn("fixer", roles)
        self.assertEqual({a["agent"] for a in build["attempts"] if a["role"] == "fixer"}, {"patch"})
        self.assertEqual([a["verdict"] for a in build["attempts"] if a["role"] == "reviewer"], ["FAIL", "PASS"])
        self.assertEqual(build["customer"], "internal")
        first, second = self.prompts("Write REVIEW.md")
        self.assertNotIn("re-check", first)  # a first look hunts freely
        self.assertIn("This is a re-check", second)  # the second look only checks its own earlier findings
        self.assertIn("weather.py:1 no input check", second)
        self.assertFalse(any("re-check" in p for p in self.prompts("Write TESTS.md")))  # the tester re-runs it all

    def test_review_only_failures_ship_with_notes(self):
        cfg = pipeline.load()
        cfg["rounds"] = 1
        crm.add_customer(self.conn, "Acme Corp", slug="acme", status="active")
        req = crm.add_request(self.conn, "acme", "cli tool that counts words")
        gid = daemon.intake(self.conn)[0]
        build = self.run_goal(gid, worker(review_fails=9), cfg=cfg)
        self.assertEqual(build["status"], "pass-with-notes", build.get("error"))
        self.assertEqual(db.get_task(self.conn, gid)["status"], "done")
        self.assertEqual(crm.get_request(self.conn, req["id"])["status"], "delivered")
        self.assertTrue(build["pr_url"])
        pr = json.loads((Path(build["dir"]) / ".factory" / "pr.json").read_text(encoding="utf-8"))
        self.assertEqual(pr["result"], "pass-with-notes")
        self.assertIn("Open review items", pr["body"])
        self.assertIn("weather.py:1 no input check", pr["body"])

    def test_failing_tests_do_not_ship_and_retry_resumes(self):
        cfg = pipeline.load()
        cfg["rounds"] = 1
        good, tests_pass = worker(), {"ok": False}

        def reply(prompt, cwd):
            out = good(prompt, cwd)
            if "Write TESTS.md" in prompt and not tests_pass["ok"]:
                (Path(cwd) / "TESTS.md").write_text("FAIL\n\n1. get_weather crashes\n", encoding="utf-8")
            return out

        gid = taskq.add_goal(self.conn, "cli tool that counts words")
        build = self.run_goal(gid, reply, cfg=cfg)
        self.assertEqual(build["status"], "fail")
        self.assertIn("tester", build["error"])
        self.assertEqual(db.get_task(self.conn, gid)["status"], "failed")
        self.assertFalse(self.git.ran("gh", "pr", "create"))
        with self.assertRaises(pipeline.PipelineError):
            pipeline.reship(self.conn, build["id"])  # a failed build is retried, not shipped

        self.assertEqual(pipeline.retry(self.conn, build["id"]), gid)
        self.assertEqual(db.get_task(self.conn, gid)["status"], "queued")
        with self.assertRaises(pipeline.PipelineError):
            pipeline.retry(self.conn, build["id"])  # already queued
        tests_pass["ok"] = True
        again = self.run_goal(gid, reply, cfg=cfg)
        self.assertEqual(again["status"], "pass", again.get("error"))
        self.assertNotEqual(again["id"], build["id"])
        roles = [a["role"] for a in again["attempts"]]
        self.assertNotIn("planner", roles)  # finished steps are not repeated
        self.assertNotIn("builder", roles)
        self.assertIn("This is a re-check", self.prompts("Write REVIEW.md")[0])  # round 0 of a retry is a re-check
        with self.assertRaises(pipeline.PipelineError):
            pipeline.retry(self.conn, again["id"])  # nothing to retry on a passed build

    def test_signed_out_github_leaves_the_build_unshipped_until_reship(self):
        crm.add_customer(self.conn, "Acme Corp", slug="acme", status="active")
        req = crm.add_request(self.conn, "acme", "MCP server that returns the weather")
        gid = daemon.intake(self.conn)[0]
        self.git = FakeGit(fail=[("gh", "pr", "create")])
        build = self.run_goal(gid, worker())
        self.assertEqual(build["status"], "unshipped")
        self.assertIn("pr create failed", build["error"])
        self.assertFalse(build["pr_url"])
        self.assertEqual(db.get_task(self.conn, gid)["status"], "done")  # the work is done; no agent runs again
        self.assertNotEqual(crm.get_request(self.conn, req["id"])["status"], "delivered")

        still = pipeline.reship(self.conn, build["id"], exec=self.git)
        self.assertEqual(still["status"], "unshipped")
        runs = self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        shipped = pipeline.reship(self.conn, build["id"], exec=FakeGit())
        self.assertEqual(shipped["status"], "pass")
        self.assertEqual(shipped["pr_url"], "https://github.com/Choaterboater/Factory/pull/4242")
        self.assertFalse(shipped["error"])
        self.assertEqual(crm.get_request(self.conn, req["id"])["status"], "delivered")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0], runs)
        self.assertEqual(pipeline.reship(self.conn, build["id"], exec=FakeGit(fail=[("gh",)]))["status"], "pass")

    def test_github_auth_status(self):
        from factory import github
        self.assertEqual(github.auth_status(FakeGit()), {"ok": True, "detail": ""})
        bad = github.auth_status(FakeGit(fail=[("gh", "auth", "status")]))
        self.assertFalse(bad["ok"])
        self.assertIn("invalid", bad["detail"])

    def test_guess_kind_and_slug(self):
        self.assertEqual(pipeline.guess_kind("MCP server that returns the weather"), "mcp-python")
        self.assertEqual(pipeline.guess_kind("an MCP server in TypeScript"), "mcp-ts")
        self.assertEqual(pipeline.guess_kind("REST api for invoices"), "api-fastapi")
        self.assertEqual(pipeline.guess_kind("PowerShell script to clean temp"), "scripts-powershell")
        self.assertEqual(pipeline.guess_kind("landing page for a bakery"), "web-react-vite")
        self.assertEqual(pipeline.guess_kind("ESP32-S3 status light that polls a web api"), "firmware-esp32")
        self.assertEqual(pipeline.guess_kind("firmware for an MCP server button"), "firmware-esp32")
        self.assertIsNone(pipeline.guess_kind("think about pricing"))
        self.assertEqual(pipeline.project_slug("MCP server that returns the weather"), "mcp-weather")

    def test_firmware_job_is_scaffolded_and_built_by_volt(self):
        gid = taskq.add_goal(self.conn, "ESP32 firmware: status light on the onboard LED")
        build = self.run_goal(gid, worker())
        self.assertEqual(build["status"], "pass", build.get("error"))
        self.assertEqual(build["kind"], "firmware-esp32")
        self.assertTrue((Path(build["dir"]) / "platformio.ini").is_file())
        self.assertEqual({a["role"]: a["agent"] for a in build["attempts"]}["builder"], "volt")
        self.assertIn("pio run", self.gates)

    def test_work_on_an_existing_project_is_not_rescaffolded(self):
        proj = Path(self.home, "worktrees", "nes-project-nes-cart-jukebox", "projects", "nes-project", "nes-cart-jukebox")
        (proj / ".factory").mkdir(parents=True)
        (proj / ".factory" / "project.json").write_text(json.dumps({"commands": {"build": "make it", "test": "try it"}}))
        (proj / "README.md").write_text("# NES cart jukebox\n", encoding="utf-8")
        # the wording says "api"; the project decides, not the wording
        gid = taskq.add_goal(self.conn, "Add a REST api for mapper playback", customer="nes-project",
                             project="nes-cart-jukebox")
        build = self.run_goal(gid, worker())
        self.assertEqual(build["status"], "pass", build.get("error"))
        self.assertIsNone(build["kind"])
        self.assertEqual(Path(build["dir"]), proj)
        self.assertFalse((proj / "pyproject.toml").exists())
        self.assertFalse(Path(self.home, "worktrees", "nes-project-nes-cart-jukebox", ".github").exists())
        self.assertEqual(self.gates, ["make it", "try it"])
        self.assertIn("This project already exists", self.prompts("Build what SPEC.md describes")[0])
        self.assertEqual((proj / "README.md").read_text(encoding="utf-8").splitlines()[0], "# Weather MCP")

    def test_verdict(self):
        self.assertEqual(pipeline.verdict("## PASS\nall good"), "PASS")
        self.assertEqual(pipeline.verdict("Summary\n\nVerdict: FAIL\n"), "FAIL")
        self.assertIsNone(pipeline.verdict("no idea"))

    def test_gate_failure_is_reported(self):
        proj = Path(self.home) / "p"
        (proj / ".factory").mkdir(parents=True)
        (proj / ".factory" / "project.json").write_text(json.dumps({"commands": {"build": "b", "test": "t"}}))
        res = pipeline.run_gates(proj, {}, run=lambda cmd, *a: (1 if cmd == "t" else 0, "boom"))
        self.assertFalse(res["ok"])
        self.assertTrue((proj / "GATES.md").read_text().startswith("FAIL"))

    def test_save_pipeline_validates(self):
        cfg = pipeline.load()
        self.assertEqual(pipeline.save_pipeline({"roles": cfg["roles"][:2]}), "the roles changed; reload the page")
        rows = [dict(r) for r in cfg["roles"]]
        rows[0]["prompt"] = ""
        self.assertIn("instructions", pipeline.save_pipeline({"roles": rows}))
        rows = [dict(r, enabled=False) for r in cfg["roles"]]
        self.assertIsNone(pipeline.save_pipeline({"roles": rows, "rounds": 2}))
        new = pipeline.load()
        self.assertEqual(new["rounds"], 2)
        self.assertTrue(pipeline.role_cfg(new, "builder")["enabled"])  # the builder can't be switched off
        self.assertTrue(Path(self.home, "pipeline.json").exists())


class DaemonTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="factory-daemon-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.git = FakeGit()
        self.d = daemon.Daemon(inline=True, engine=FakeEngine(reply=worker()),
                               job_opts={"exec": self.git, "gate_runner": lambda *a: (0, "ok"), "repo": self.home,
                                         "research_get": lambda *a, **k: {}, "scan": lambda: None,
                                         "crm_runner": lambda *a, **k: "[]"})
        self.conn = self.d.conn

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_tick_runs_request_end_to_end(self):
        crm.add_customer(self.conn, "Acme", slug="acme")
        crm.add_request(self.conn, "acme", "MCP server that returns the weather")
        out = self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        self.assertEqual(len(out["intake"]), 1)
        self.assertIn(out["intake"][0], out["dispatched"])
        self.assertEqual(state.list_builds(self.conn)[0]["status"], "pass")
        self.assertEqual(crm.list_requests(self.conn)[0]["status"], "delivered")

    def test_run_forever_once_starts_and_stops(self):
        self.d.run_forever(once=True)
        events = [r[0] for r in self.conn.execute("SELECT message FROM events WHERE kind = 'daemon'")]
        self.assertTrue(any(e.startswith("Daemon started") for e in events))
        self.assertIn("Daemon stopped", events)
        self.assertTrue(state.get(self.conn, "github:auth")["ok"])

    def test_unshipped_builds_ship_when_github_comes_back(self):
        gid = taskq.add_goal(self.conn, "MCP server that returns the weather")
        self.d.job_opts["exec"] = FakeGit(fail=[("gh",)])
        self.assertFalse(self.d.check_github()["ok"])
        self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        build = state.list_builds(self.conn)[0]
        self.assertEqual((build["task_id"], build["status"]), (gid, "unshipped"))
        self.d.job_opts["exec"] = self.git
        self.assertTrue(self.d.check_github()["ok"])
        build = state.get_build(self.conn, build["id"])
        self.assertEqual(build["status"], "pass")
        self.assertTrue(build["pr_url"])

    def test_pause_stops_dispatch(self):
        tid = taskq.add(self.conn, "say hi", "say hi", agent="scout")
        state.set_paused(self.conn, True)
        out = self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        self.assertEqual(out["dispatched"], [])
        self.assertEqual(db.get_task(self.conn, tid)["status"], "queued")
        self.assertEqual(db.get_agent(self.conn, "scout")["status"], "paused")
        state.set_paused(self.conn, False)
        out = self.d.tick(now=dt.datetime(2026, 1, 5, 9, 2))
        self.assertEqual(out["dispatched"], [tid])
        self.assertEqual(db.get_task(self.conn, tid)["status"], "done")

    def test_dependencies_wait(self):
        a = taskq.add(self.conn, "first", "first", agent="forge")
        b = taskq.add(self.conn, "second", "second", agent="bolt", depends_on=[a])
        self.assertEqual([t["id"] for t in taskq.ready(self.conn)], [a])
        self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        self.assertEqual(db.get_task(self.conn, a)["status"], "done")
        self.assertEqual(db.get_task(self.conn, b)["status"], "queued")  # picked up on the next tick
        self.d.tick(now=dt.datetime(2026, 1, 5, 9, 2))
        self.assertEqual(db.get_task(self.conn, b)["status"], "done")

    def test_cron_fires_once_per_minute(self):
        at = dt.datetime(2026, 1, 5, 7, 0)  # Scout: 0 7 * * *
        out = self.d.tick(now=at)
        self.assertIn("scout", [s for s, _ in out["cron"]])
        self.assertNotIn("scout", [s for s, _ in self.d.tick(now=at)["cron"]])
        self.assertIn("ledger", [s for s, _ in self.d.tick(now=dt.datetime(2026, 1, 5, 8, 0))["cron"]])

    def test_rate_limit_requeues(self):
        tid = taskq.add(self.conn, "x", "x", agent="forge")
        self.d.engine = FakeEngine(output="Error: usage limit reached. resets at 5pm", exit_code=1)
        self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        t = db.get_task(self.conn, tid)
        self.assertEqual(t["status"], "queued")
        self.assertIn("retry_at", taskq.meta(t))
        self.assertEqual(db.get_agent(self.conn, "forge")["status"], "waiting")
        self.assertIn("fake", usage.limited_engines(self.conn))

    def test_harvest_ideas_and_skills(self):
        got = daemon.harvest(self.conn, "IDEA: invoice reminder bot\n- SKILL: retry-http: retry flaky HTTP calls\n", "scout")
        self.assertEqual(len(got["ideas"]), 1)
        self.assertTrue((agents.shared_skills_dir() / "retry-http" / "SKILL.md").exists())
        self.assertIn("retry-http", [s.name for s in agents.find_agent("forge").skills])

    def test_customer_agent_checks_in_and_files_notes(self):
        crm.add_customer(self.conn, "Acme", slug="acme")
        crm.add_request(self.conn, "acme", "Fix the login page")
        agents.new_agent("Penny", "Account manager", ["billing"], schedule="0 9 * * 1-5", customers=["acme"])
        agents.sync_db(self.conn)
        self.d.engine = FakeEngine(output="NOTE: acme: login fix has waited a week, chase it\nNOTE: follow up on invoice\n")
        out = self.d.tick(now=dt.datetime(2026, 1, 5, 9, 0))
        self.assertIn("penny", [s for s, _ in out["cron"]])
        self.d.tick(now=dt.datetime(2026, 1, 5, 9, 1))
        prompt = self.d.engine.calls[-1]["prompt"]
        self.assertIn("account check-in", prompt)
        self.assertIn("Fix the login page", prompt)  # the customer's CRM brief is in context
        notes = [a["body"] for a in crm.list_activity(self.conn, "acme") if a.get("author") == "penny"]
        self.assertIn("login fix has waited a week, chase it", notes)
        self.assertIn("follow up on invoice", notes)  # unprefixed note goes to Penny's only customer

    def test_customer_agents_get_their_customers_work_only(self):
        agents.new_agent("Juniper", "Builder", ["python"], roles=["builder"], customers=["acme"])
        roster = agents.list_agents()
        self.assertEqual(learning.route(self.conn, "python cli", "builder", roster=roster, customer="acme").slug, "juniper")
        self.assertNotEqual(learning.route(self.conn, "python cli", "builder", roster=roster, customer="globex").slug,
                            "juniper")
        self.assertNotEqual(learning.route(self.conn, "python cli", "builder", roster=roster).slug, "juniper")

    def test_atlas_turns_ideas_into_goals(self):
        state.put(self.conn, "auto_ideas", True)
        iid = state.add_idea(self.conn, "Weather MCP server", source="scout")
        out = daemon.atlas_job(self.conn, agents.find_agent("atlas"))
        self.assertIn("goal", out)
        self.assertEqual(state.list_ideas(self.conn)[0]["status"], "queued")
        self.assertTrue(iid)

    def test_atlas_builds_ideas_in_rank_order(self):
        state.put(self.conn, "auto_ideas", True)
        atlas = agents.find_agent("atlas")
        first = state.add_idea(self.conn, "Disk usage report", source="scout")
        held = state.add_idea(self.conn, "Windows admin MCP server", source="scout", atlas={"rank": 1, "hold": True})
        lead = state.add_idea(self.conn, "Learn from trending repo a/b: a thing", source="trending")
        best = state.add_idea(self.conn, "Invoice reminder bot", source="scout", atlas={"rank": 2})
        state.add_idea(self.conn, "Shortlinks api", source="manual", atlas={"rank": 5})

        def status(iid):
            return next(i["status"] for i in state.list_ideas(self.conn) if i["id"] == iid)

        self.assertIn(f"idea {best} ->", daemon.atlas_job(self.conn, atlas))  # rank 2 beats rank 5 and unranked
        self.assertEqual(daemon.atlas_job(self.conn, atlas), "queue busy")
        self.conn.execute("UPDATE tasks SET status='done'")
        self.conn.commit()
        daemon.atlas_job(self.conn, atlas)
        self.conn.execute("UPDATE tasks SET status='done'")
        self.conn.commit()
        self.assertIn(f"idea {first} ->", daemon.atlas_job(self.conn, atlas))  # then the oldest unranked one
        self.conn.execute("UPDATE tasks SET status='done'")
        self.conn.commit()
        self.assertEqual(daemon.atlas_job(self.conn, atlas), "no ideas")
        self.assertEqual((status(held), status(lead)), ("new", "new"))  # held and raw trending leads wait

        daemon.set_hold(self.conn, next(i for i in state.list_ideas(self.conn) if i["id"] == held), False)
        self.assertIn(f"idea {held} ->", daemon.atlas_job(self.conn, atlas))

    def test_ideas_about_an_existing_project_go_to_it(self):
        (Path(self.home) / "projects" / "nes-project" / "nes-cart-jukebox").mkdir(parents=True)
        (Path(self.home) / "projects" / "internal" / "notes").mkdir(parents=True)
        got = daemon.harvest(self.conn, "IDEA: [NES-Project/nes-cart-jukebox] play mapper 4 carts\n"
                                        "IDEA: add a seek bar to nes-cart-jukebox\n"
                                        "IDEA: an app that takes notes\n", "scout")
        tagged, named, fresh = [next(i for i in state.list_ideas(self.conn) if i["id"] == n) for n in got["ideas"]]
        self.assertEqual(tagged["text"], "play mapper 4 carts")
        self.assertEqual(daemon.idea_target(tagged), ("nes-project", "nes-cart-jukebox"))
        self.assertEqual(daemon.idea_target(named), ("nes-project", "nes-cart-jukebox"))
        self.assertEqual(daemon.idea_target(fresh), ("internal", None))  # "notes" alone is just a word
        goal = db.get_task(self.conn, daemon.idea_to_goal(self.conn, tagged))
        self.assertEqual((taskq.meta(goal)["customer"], taskq.meta(goal)["project_name"]),
                         ("nes-project", "nes-cart-jukebox"))


if __name__ == "__main__":
    unittest.main()
