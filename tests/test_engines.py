import io, json, os, sys, tarfile, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import engines
from factory.engines import (MISSING, ClaudeEngine, CliEngine, CodexEngine, CopilotEngine, Engine, FakeEngine,
                             ManagedEngine, chain, default_order, engine_status, get_engine, managed,
                             run_with_fallback, usable)
from factory.engines.cli import make_cli_engine


class PyEngine(Engine):
    """Real subprocess engine: runs python -c SCRIPT with the prompt on stdin."""
    name, binary = "py", sys.executable

    def __init__(self, script):
        super().__init__()
        self.script = script

    def command(self, prompt, model, cwd):
        return ["-c", self.script]

    def executable(self):
        return sys.executable


class EngineTest(unittest.TestCase):
    def test_registry_defaults_to_claude_opus(self):
        e = get_engine()
        self.assertIsInstance(e, ClaudeEngine)
        self.assertEqual(e.default_model, "opus")
        with self.assertRaises(KeyError):
            get_engine("nope")
        names = [x["name"] for x in engine_status()]
        self.assertEqual(names[0], "claude")  # first in the fallback order
        self.assertTrue({"claude", "copilot", "codex", "gemini", "aider", "goose", "claude-managed"} <= set(names))
        self.assertNotIn("fake", names)
        self.assertIsInstance(get_engine("claude-code"), ClaudeEngine)  # PR #1's name still works

    def test_full_access_flags(self):
        self.assertIn("--dangerously-skip-permissions", ClaudeEngine().command("p", "opus", "."))
        self.assertEqual(ClaudeEngine().command("p", "opus", ".")[-2:], ["--model", "opus"])
        cp = CopilotEngine().command("do it", None, ".")
        self.assertEqual(cp[:2], ["-p", "do it"])
        self.assertIn("--allow-all-tools", cp)
        cx = CodexEngine().command("p", "gpt-5", "/w")
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", cx)
        self.assertEqual(cx[-1], "-")  # prompt via stdin
        self.assertIn("/w", cx)

    def test_missing_cli_is_reported_not_raised(self):
        res = ClaudeEngine(binary="definitely-not-a-real-cli-xyz").run("hi")
        self.assertEqual((res.exit_code, res.status, res.ok), (MISSING, "missing-engine", False))
        self.assertIn("not found", res.error)

    def test_claude_json_parse(self):
        out = "noise\n" + json.dumps({"type": "result", "result": "built it", "total_cost_usd": 0.42,
                                      "num_turns": 3, "usage": {"input_tokens": 10, "output_tokens": 5}})
        text, usage, cost = ClaudeEngine().parse(out, "")
        self.assertEqual((text, cost, usage["num_turns"], usage["output_tokens"]), ("built it", 0.42, 3, 5))
        self.assertEqual(ClaudeEngine().parse("plain text", ""), ("plain text", {}, None))

    def test_codex_token_parse(self):
        text, usage, _ = CodexEngine().parse("final answer\n", "...\ntokens used: 12,345\n")
        self.assertEqual((text, usage), ("final answer", {"total_tokens": 12345}))

    def test_real_subprocess_stdin_cwd_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            e = PyEngine("import sys, os; print(sys.stdin.read().upper() + '@' + os.path.basename(os.getcwd())); "
                         "print('warn', file=sys.stderr); sys.exit(3)")
            res = e.run("hello", cwd=d, timeout=60)
            self.assertEqual(res.exit_code, 3)
            self.assertEqual(res.output, f"HELLO@{os.path.basename(d)}")
            self.assertEqual((res.status, res.error), ("failed", "warn"))
            self.assertGreaterEqual(res.duration_secs, 0)

    def test_timeout_kills_process(self):
        res = PyEngine("import time; time.sleep(60)").run("x", timeout=1)
        self.assertTrue(res.timed_out)
        self.assertEqual(res.status, "timeout")
        self.assertLess(res.duration_secs, 30)

    def test_long_argv_prompt_goes_to_file(self):
        class ArgEngine(PyEngine):
            prompt_via_stdin = False

            def command(self, prompt, model, cwd):
                return ["-c", "import sys; print(sys.argv[1])", prompt]

        with tempfile.TemporaryDirectory() as d:
            e = ArgEngine("")
            e.max_arg_prompt = 50
            res = e.run("x" * 200, cwd=d, timeout=60)
            self.assertIn("Read that file", res.output)
            files = list((Path(d) / ".factory").glob("prompt-*.md"))
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].read_text(encoding="utf-8"), "x" * 200)
            self.assertEqual(e.run("short", cwd=d, timeout=60).output, "short")

    def test_fake_engine_records_calls(self):
        e = FakeEngine(reply=lambda p, cwd: p[::-1], cost_usd=0.1)
        res = e.run("abc", cwd="here", model="m")
        self.assertEqual((res.output, res.ok, res.cost_usd, res.model), ("cba", True, 0.1, "m"))
        self.assertEqual(e.calls[0]["prompt"], "abc")
        self.assertEqual(res.to_dict()["status"], "ok")

    def test_env_is_merged(self):
        res = PyEngine("import os; print(os.environ['FACTORY_X'])").run(
            "", env={"FACTORY_X": "yes"}, timeout=60)
        self.assertEqual(res.output, "yes")


class HarnessTest(unittest.TestCase):
    """harnesses.json registry, generic CLI engines and the fallback chain (salvaged from PR #1)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        engines._register_all()
        self.tmp.cleanup()

    def test_cli_engine_substitutes_and_adds_model_flag(self):
        e = get_engine("gemini")
        self.assertIsInstance(e, CliEngine)
        self.assertEqual(e.binary, "gemini")
        self.assertFalse(e.prompt_via_stdin)
        self.assertEqual(e.command("do it", "pro", "/w"), ["--yolo", "-p", "do it", "--model", "pro"])
        self.assertEqual(get_engine("goose").command("x", "m", "/w"), ["run", "-t", "x"])  # no model_flag

    def test_cli_engine_runs_real_process_argv_and_stdin(self):
        argv = make_cli_engine("argv", {"cmd": [sys.executable, "-c", "import sys; print(sys.argv[1] + sys.argv[2])",
                                                  "{prompt}", "@{dir}"]})()
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(argv.run("hi", cwd=d, timeout=60).output, f"hi@{d}")
        stdin = make_cli_engine("stdin", {"cmd": [sys.executable, "-c", "import sys; print(sys.stdin.read()[::-1])"]})()
        self.assertTrue(stdin.prompt_via_stdin)
        self.assertEqual(stdin.run("abc", timeout=60).output, "cba")

    def test_home_override_disables_adds_and_reorders(self):
        (self.home / "harnesses.json").write_text(json.dumps({
            "order": ["claude", "mine", "gemini"],
            "engines": {"gemini": {"enabled": False}, "mine": {"cmd": [sys.executable, "-c", "print(1)"]}}}))
        self.assertEqual(default_order(), ["claude", "mine"])
        self.assertTrue(usable("mine"))
        self.assertFalse(usable("gemini"))
        self.assertEqual(get_engine("mine").run("x", timeout=60).output, "1")

    def test_pr1_flat_format_override(self):
        (self.home / "harnesses.json").write_text(json.dumps({
            "_comment": "x", "goose": {"cmd": ["goose"], "enabled": False}}))
        self.assertNotIn("goose", default_order())

    def test_needs_and_roles_gate_usable(self):
        m = ManagedEngine(client=object())
        self.assertFalse(m.available())  # no agent.json yet
        (self.home / "agent.json").write_text("{}")
        self.assertTrue(m.available())
        self.assertFalse(usable("claude-managed", role="tester"))  # builder-only

    def test_chain_dedupes_and_respects_agent_fallback(self):
        self.assertEqual(chain("claude", ["codex", "claude", "claude-code"]), ["claude", "codex"])
        self.assertEqual(chain("codex")[:2], ["codex", "claude"])

    def test_run_with_fallback_moves_on_and_passes_model_to_first_only(self):
        fakes = {"a": FakeEngine(exit_code=1, output="boom"), "b": FakeEngine(output="ok")}
        fakes["a"].name, fakes["b"].name = "a", "b"
        res = run_with_fallback("task", engines=["a", "b"], model="opus", factory=fakes.__getitem__)
        self.assertTrue(res.ok)
        self.assertEqual(res.result.output, "ok")
        self.assertEqual([x.engine for x in res.attempts], ["a", "b"])
        self.assertEqual((fakes["a"].calls[0]["model"], fakes["b"].calls[0]["model"]), ("opus", None))

    def test_run_with_fallback_skips_missing_engines(self):
        (self.home / "harnesses.json").write_text(json.dumps({"engines": {
            "gone": {"cmd": ["definitely-not-a-real-cli-xyz", "{prompt}"]},
            "py": {"cmd": [sys.executable, "-c", "import sys; print('py:' + sys.argv[1])", "{prompt}"]}}}))
        res = run_with_fallback("hi", engines=["gone", "py"], timeout=60)
        self.assertEqual(res.result.output, "py:hi")
        self.assertEqual(res.attempts[0].error, "not available")
        none = run_with_fallback("hi", engines=["gone"])
        self.assertFalse(none.ok)


class FakeStream:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        return iter(self.events)

    def __exit__(self, *a):
        return False


class FakeManagedClient:
    """Stands in for anthropic.Anthropic(): records calls, streams canned events, serves one app.tar.gz."""

    def __init__(self, archive: bytes, result="satisfied"):
        ev = lambda **k: SimpleNamespace(**k)  # noqa: E731
        self.sent, self.created = [], {}
        self.events = [
            ev(type="agent.message", content=[ev(type="text", text="building")]),
            ev(type="agent.tool_use", name="bash", id="tu1", evaluated_permission="ask"),
            ev(type="span.outcome_evaluation_end", iteration=0, result=result, explanation="rubric met"),
            ev(type="session.status_idle", stop_reason=ev(type="end_turn")),
        ]
        files = [ev(id="f1", filename="outputs/app.tar.gz"), ev(id="f2", filename="README.md")]
        blobs = {"f1": archive, "f2": b"# readme"}
        sessions = SimpleNamespace(
            create=lambda **k: self.created.update(k) or ev(id="sess_1"),
            events=SimpleNamespace(stream=lambda session_id: FakeStream(self.events),
                                   send=lambda session_id, events: self.sent.extend(events)))
        self.beta = SimpleNamespace(
            sessions=sessions,
            files=SimpleNamespace(
                list=lambda scope_id, betas: files,
                upload=lambda file: ev(id="cat_1"),
                download=lambda fid: ev(write_to_file=lambda p: Path(p).write_bytes(blobs[fid]))),
            environments=SimpleNamespace(create=lambda **k: ev(id="env_1")),
            agents=SimpleNamespace(create=lambda **k: ev(id="agent_1", version=3)))


class ManagedEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _archive(self) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            data = b"print('hi')\n"
            info = tarfile.TarInfo("main.py")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        return buf.getvalue()

    def test_setup_then_run_builds_into_cwd(self):
        client = FakeManagedClient(self._archive())
        cfg = managed.setup(client)
        self.assertEqual(cfg, {"environment_id": "env_1", "agent_id": "agent_1", "agent_version": 3})
        self.assertEqual(json.loads((self.home / "agent.json").read_text())["agent_id"], "agent_1")
        out = self.home / "proj"
        res = ManagedEngine(client=client, budget_usd=2).run("Build a todo app", cwd=out)
        self.assertTrue(res.ok, res.error)
        self.assertEqual((out / "main.py").read_text(), "print('hi')\n")
        self.assertEqual(res.usage["session_id"], "sess_1")
        self.assertIn("building", res.output)
        self.assertEqual(client.created["budget"]["max_list_cost"]["amount"], "200")
        self.assertEqual(client.sent[0]["type"], "user.define_outcome")
        self.assertEqual(client.sent[1], {"type": "user.tool_confirmation", "tool_use_id": "tu1", "result": "allow"})

    def test_unsatisfied_grader_fails(self):
        client = FakeManagedClient(self._archive(), result="needs_revision")
        managed.setup(client)
        res = ManagedEngine(client=client).run("x", cwd=self.home / "p")
        self.assertFalse(res.ok)
        self.assertIn("needs_revision", res.error)

    def test_missing_setup_reports_missing(self):
        res = ManagedEngine(client=FakeManagedClient(b"")).run("x", cwd=self.home)
        self.assertEqual(res.status, "missing-engine")


if __name__ == "__main__":
    unittest.main()
