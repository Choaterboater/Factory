import io, json, tarfile, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import agent


def tarball():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"print('hi')\n"
        info = tarfile.TarInfo("app/main.py"); info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class FakeStream:
    def __init__(self, events): self.events = events
    def __enter__(self): return iter(self.events)
    def __exit__(self, *a): return False


class FakeClient:
    """Just enough of anthropic.Anthropic().beta for agent.py, recording what was sent."""
    def __init__(self, events, outputs):
        self.sent, self.created = [], {}
        files = {"f1": ("../../README.md", b"# App\n"), "f2": ("app.tar.gz", tarball())}
        sessions = NS(
            create=lambda **kw: self.created.setdefault("session", kw) and NS(id="sesn_1"),
            events=NS(stream=lambda session_id: FakeStream(events),
                      send=lambda session_id, events: self.sent.extend(events)))
        self.beta = NS(
            sessions=sessions,
            files=NS(upload=lambda file: NS(id="file_catalog"),
                     list=lambda **kw: [NS(id=i, filename=files[i][0]) for i in outputs],
                     download=lambda fid: NS(write_to_file=lambda p: Path(p).write_bytes(files[fid][1]))),
            environments=NS(create=lambda **kw: NS(id="env_1")),
            agents=NS(create=lambda **kw: NS(id="agent_1", version=3)))


def text(t): return NS(type="agent.message", content=[NS(type="text", text=t)])
def idle(reason): return NS(type="session.status_idle", stop_reason=NS(type=reason))


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "registry.json").write_text("{}")
        (d / "agent.json").write_text(json.dumps({"environment_id": "env_1", "agent_id": "agent_1", "agent_version": 3}))
        self.patches = [mock.patch.object(agent, "HERE", d), mock.patch.object(agent, "CONFIG", d / "agent.json"),
                        mock.patch.object(agent, "APPS", d / "apps"), mock.patch("sys.stdout", io.StringIO()),
                        mock.patch.object(agent.time, "sleep")]
        for p in self.patches: p.start()
        self.dir = d

    def tearDown(self):
        for p in self.patches: p.stop()
        self.tmp.cleanup()

    def test_build_runs_outcome_denies_unattended_and_downloads_app(self):
        ask = NS(type="agent.tool_use", id="sevt_9", name="bash", input={"command": "curl x"}, evaluated_permission="ask")
        events = [text("building"), ask, idle("requires_action"),  # waiting on us: must keep streaming
                  NS(type="span.outcome_evaluation_end", iteration=0, result="satisfied", explanation="all met"),
                  idle("end_turn"), text("never read")]
        c = FakeClient(events, ["f1", "f2"])
        with mock.patch("sys.stdin.isatty", return_value=False):
            agent.main(["build", "Todo App!", "--budget", "3"], client=c)
        outcome, confirm = c.sent
        self.assertEqual(outcome["type"], "user.define_outcome")
        self.assertIn("Todo App!", outcome["description"])
        self.assertEqual(confirm, {"type": "user.tool_confirmation", "tool_use_id": "sevt_9", "result": "deny"})
        s = c.created["session"]
        self.assertEqual(s["budget"]["max_list_cost"], {"amount": "300", "currency": "USD"})
        self.assertEqual(s["resources"][0]["mount_path"], "/workspace/catalog.json")
        out = self.dir / "apps" / "todo-app"
        self.assertEqual((out / "README.md").read_text(), "# App\n")  # "../../" stripped
        self.assertEqual((out / "app" / "app" / "main.py").read_text(), "print('hi')\n")
        self.assertTrue((out / "STATUS.md").read_text().startswith("PASS"))

    def test_build_fails_when_not_satisfied_or_budget_hit(self):
        for events in ([NS(type="span.outcome_evaluation_end", iteration=4, result="max_iterations_reached", explanation=""),
                        idle("end_turn")], [idle("budget_reached")]):
            with self.assertRaises(SystemExit):
                agent.main(["build", "x"], client=FakeClient(events, []))

    def test_setup_runs_once(self):
        (self.dir / "agent.json").unlink()
        c = FakeClient([], [])
        agent.main(["setup"], client=c)
        self.assertEqual(json.loads((self.dir / "agent.json").read_text()),
                         {"environment_id": "env_1", "agent_id": "agent_1", "agent_version": 3})
        c.beta.agents.create = lambda **kw: self.fail("created a second agent")
        agent.main(["setup"], client=c)

    def test_bad_args(self):
        for argv in (["build", "x", "--rounds", "0"], ["build", "x", "--budget", "0"]):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
                agent.main(argv, client=FakeClient([], []))


if __name__ == "__main__":
    unittest.main()
