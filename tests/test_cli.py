import contextlib, io, os, tempfile, unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import agents, cli, db, runner
from factory.engines import MISSING, EngineResult, FakeEngine
from factory.roster import ROSTER


class HomeCase(unittest.TestCase):
    """Point FACTORY_HOME at a temp dir so nothing touches the real checkout."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": str(self.home)})
        self.env.start()
        os.environ.pop("FACTORY_DB", None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class CliTest(HomeCase):
    def test_init_list_show_rename_icon(self):
        code, out, _ = self.cli("init")
        self.assertEqual(code, 0)
        self.assertTrue((self.home / "factory.db").exists())
        self.assertIn(f"seeded {len(ROSTER)} agents", out)
        _, out, _ = self.cli("agents", "list", "--status")
        self.assertIn("Sentinel", out)
        self.assertIn("idle", out)
        _, out, _ = self.cli("agents", "show", "lens", "--json")
        self.assertIn('"slug": "lens"', out)
        self.cli("agents", "rename", "lens", "Spyglass")
        self.assertTrue((self.home / "agents" / "spyglass" / "icon.svg").exists())
        _, out, _ = self.cli("agents", "icon", "all")
        self.assertEqual(len(out.strip().splitlines()), len(ROSTER))
        _, out, _ = self.cli("agents", "role", "tester")
        self.assertIn("Sentinel", out)
        _, out, _ = self.cli("agents", "role", "builder", "an mcp server for jira")
        self.assertIn("Relay", out)
        self.cli("agents", "new", "Quill", "--role", "Technical writer", "--specialties", "docs,markdown")
        self.assertEqual(agents.find_agent("quill").specialties, ["docs", "markdown"])
        with closing(db.connect()) as conn:
            self.assertEqual(db.get_agent(conn, "quill")["role"], "Technical writer")

    def test_customer_agents(self):
        self.cli("init")
        self.cli("crm", "customer", "add", "Acme Corp", "--slug", "acme")
        code, _, err = self.cli("agents", "new", "Penny", "--role", "Account manager", "--customer", "Acme Corp",
                                "--schedule", "0 9 * * 1-5")
        self.assertEqual(code, 0, err)
        self.assertEqual(agents.find_agent("penny").customers, ["acme"])
        self.assertEqual(self.cli("agents", "assign", "forge", "acme")[0], 0)
        _, out, _ = self.cli("agents", "list")
        self.assertIn("customers: acme", out)
        _, out, _ = self.cli("agents", "role", "builder", "an mcp server", "--customer", "acme")
        self.assertIn("Forge", out)
        self.cli("agents", "unassign", "forge", "acme")
        self.assertEqual(agents.find_agent("forge").customers, [])

    def test_agents_run_with_fake_engine(self):
        self.cli("init")
        code, out, err = self.cli("agents", "run", "shell", "write a backup script", "--engine", "fake",
                                  "--project", "acme/ops")
        self.assertEqual(code, 0)
        self.assertIn("done", out)
        self.assertIn("ok via fake", err)
        self.assertTrue((self.home / "projects" / "acme" / "ops").is_dir())
        with closing(db.connect()) as conn:
            run = db.list_runs(conn)[0]
            self.assertEqual((run["agent"], run["status"]), ("shell", "ok"))
            self.assertIn("write a backup script", run["prompt"])
            self.assertEqual(db.get_task(conn, run["task_id"])["status"], "done")

    def test_scanner_commands_still_registered(self):
        parser = cli.build_parser()
        for cmd in ("scan", "add", "list", "build", "report", "serve", "engines", "init"):
            self.assertIn(cmd, parser._subparsers._group_actions[0].choices)


class RunnerTest(HomeCase):
    def setUp(self):
        super().setUp()
        agents.seed()
        self.conn = db.connect(":memory:")
        self.agent = agents.find_agent("bolt")

    def test_failure_and_crash_are_recorded(self):
        run, res = runner.run_agent(self.conn, self.agent, "make an api", engine=FakeEngine(exit_code=2))
        self.assertEqual((run["status"], db.get_agent(self.conn, "bolt")["status"]), ("failed", "error"))
        boom = FakeEngine(reply=lambda p, c: 1 / 0)
        run, res = runner.run_agent(self.conn, self.agent, "again", engine=boom)
        self.assertIn("ZeroDivisionError", run["error"])
        self.assertEqual(db.get_task(self.conn, run["task_id"])["status"], "failed")

    def test_budget_hard_stop(self):
        eng = FakeEngine(cost_usd=1000.0)
        runner.run_agent(self.conn, self.agent, "expensive", engine=eng)
        with self.assertRaises(runner.BudgetExceeded):
            runner.run_agent(self.conn, self.agent, "more", engine=eng)
        row = db.get_agent(self.conn, "bolt")
        self.assertEqual((row["status"], row["status_detail"]), ("paused", "budget"))
        run, _ = runner.run_agent(self.conn, self.agent, "urgent", engine=eng, ignore_budget=True)
        self.assertEqual(run["status"], "ok")
        self.assertEqual(len(eng.calls), 2)

    def test_fallback_chain_records_each_attempt(self):
        class Missing(FakeEngine):
            def run(self, prompt, cwd=None, model=None, timeout=None, env=None):
                return EngineResult(self.name, model, MISSING, "", 0.0, error="not installed")

        made = {"claude": Missing(), "codex": FakeEngine(exit_code=1), "copilot": FakeEngine(output="shipped")}
        for name, e in made.items():
            e.name = name
        self.agent.fallback = ["codex", "copilot", "gemini"]
        run, res = runner.run_agent(self.conn, self.agent, "make an api", engine_factory=made.__getitem__)
        self.assertEqual((res.engine, res.output, run["status"]), ("copilot", "shipped", "ok"))
        runs = db.list_runs(self.conn)
        self.assertEqual(sorted(r["engine"] for r in runs), ["claude", "codex", "copilot"])
        self.assertEqual(made["codex"].calls[0]["model"], "fake-model")  # its own default, not the agent's "opus"
        self.assertEqual(db.get_task(self.conn, run["task_id"])["status"], "done")

    def test_no_fallback_uses_only_agent_engine(self):
        made = {"claude": FakeEngine(exit_code=1), "codex": FakeEngine()}
        made["claude"].name = "claude"
        run, res = runner.run_agent(self.conn, self.agent, "x", engine_factory=made.__getitem__, fallback=False)
        self.assertFalse(res.ok)
        self.assertEqual(made["codex"].calls, [])
        self.assertEqual(made["claude"].calls[0]["model"], "opus")


class DelegatedCommandsTest(unittest.TestCase):
    def test_crm_templates_and_new_run_through_factory_cli(self):
        from factory import crm
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FACTORY_HOME": d}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["crm", "customer", "add", "Acme Corp", "--slug", "acme"]), 0)
                self.assertEqual(cli.main(["templates", "list"]), 0)
                self.assertEqual(cli.main(["new", "cli-python", "--name", "tool", "--customer", "acme",
                                           "--standalone"]), 0)
            with closing(crm.connect()) as conn:  # same factory.db under FACTORY_HOME as the agents layer
                self.assertEqual(crm.get_customer(conn, "acme")["name"], "Acme Corp")
            self.assertTrue((Path(d) / "factory.db").exists())
            self.assertIn("cli-python", out.getvalue())
            self.assertTrue((Path(d) / "projects" / "acme" / "tool" / ".factory" / "project.json").exists())

    def test_root_shims_alias_the_package_modules(self):
        import factory_crm, factory_templates
        from factory import crm, templates
        self.assertIs(factory_crm, crm)
        self.assertIs(factory_templates, templates)
        self.assertTrue((templates.TEMPLATES_DIR / "cli-python" / "template.toml").exists())


if __name__ == "__main__":
    unittest.main()
