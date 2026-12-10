"""claude-managed: a Claude Managed Agent that builds in Anthropic's cloud sandbox (ported from PR #1's agent.py).

One-time setup creates the sandbox environment and the agent and saves their ids to FACTORY_HOME/agent.json:

    factory engines setup-managed

Each run opens a session with a spend cap, sends the task as an outcome graded against a rubric, streams
until idle, then downloads the outputs and unpacks app.tar.gz into the working folder. Tool confirmations
are auto-allowed (full access). Needs the `anthropic` package (`pip install -e .[managed]`) and Anthropic
credentials (`ant auth login` or ANTHROPIC_API_KEY)."""
import importlib.util
import json
import os
import tarfile
import time
from pathlib import Path

from .. import config
from .base import MISSING, Engine, EngineResult, LiveLog

OUT = "/mnt/session/outputs"
BETAS = ["managed-agents-2026-04-01"]

SYSTEM = f"""You are an app factory. You turn a short description into a small, complete, working app.

How to work:
- Build in /workspace/app. Pick the simplest stack that fits; no framework the app does not need.
- /workspace/catalog.json lists GitHub repos trending today, this week and this month (name, url, language,
  license, build recipe). If one is a good base or reference for the request, clone it (git clone --depth 1) and
  build on it; credit it in the README and respect its license. Otherwise start fresh.
- Write tests and run them. Run the app's build. Fix failures until everything passes. Never claim a test
  passed without running it.
- When done, write to {OUT}/: app.tar.gz (the whole app, without node_modules, .venv, target or build output)
  and README.md (what it does, how to install, run and test it in one or two commands each, what it was based on).
"""

RUBRIC = f"""# App rubric
- {OUT}/app.tar.gz exists and unpacks to the app's source
- {OUT}/README.md says what the app does and gives the exact install, run and test commands
- Every feature named in the request is implemented, none stubbed or marked TODO
- The app has automated tests that cover its main features
- The test command was run in the sandbox and passed, and the output shows it
- The build or start command was run in the sandbox and succeeded
- No secrets, API keys or personal data are in the code
- If a trending repo was used, the README names it and its license
"""


def config_path() -> Path:
    return config.home() / "agent.json"


def _client():
    import anthropic
    return anthropic.Anthropic()


def setup(client=None, model: str = "claude-opus-5-5") -> dict:
    """Create the sandbox environment and the managed agent; save ids to FACTORY_HOME/agent.json."""
    if config_path().exists():
        return json.loads(config_path().read_text(encoding="utf-8"))
    client = client or _client()
    env = client.beta.environments.create(
        name="app-factory",
        config={"type": "cloud", "networking": {
            "type": "limited", "allow_package_managers": True, "allow_mcp_servers": False,
            "allowed_hosts": ["github.com", "codeload.github.com", "objects.githubusercontent.com"]}},
    )
    agent = client.beta.agents.create(
        name="App Factory", model=model, system=SYSTEM,
        tools=[{"type": "agent_toolset_20260401",
                "default_config": {"enabled": True, "permission_policy": {"type": "auto"}}}],
    )
    cfg = {"environment_id": env.id, "agent_id": agent.id, "agent_version": agent.version}
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cfg


class ManagedEngine(Engine):
    name, binary, default_model = "claude-managed", "", "claude-opus-5-5"

    def __init__(self, binary=None, extra_args=None, client=None, budget_usd: float | None = None, rounds: int = 5):
        super().__init__(binary, extra_args)
        self._client = client
        self.budget_usd = budget_usd or float(os.environ.get("FACTORY_MANAGED_BUDGET", "10"))
        self.rounds = rounds

    def executable(self):
        return str(config_path()) if self.available() else None

    def available(self) -> bool:
        if not config_path().exists():
            return False
        if self._client is not None:
            return True
        return importlib.util.find_spec("anthropic") is not None

    def run(self, prompt, cwd=None, model=None, timeout=None, env=None, log=None) -> EngineResult:
        live = LiveLog(log, self) if log else None
        try:
            return self._run(prompt, cwd, model, timeout, live)
        finally:
            if live:
                live.close()

    def _run(self, prompt, cwd, model, timeout, live) -> EngineResult:
        cwd = Path(cwd or os.getcwd())
        started = time.monotonic()
        if not self.available():
            return EngineResult(self.name, model, MISSING, "", 0.0,
                                error="claude-managed needs `pip install anthropic` and `factory engines setup-managed`")
        client = self._client or _client()
        cfg = json.loads(config_path().read_text(encoding="utf-8"))
        resources = []
        registry = config.home() / "registry.json"
        if registry.exists():
            with open(registry, "rb") as f:
                catalog = client.beta.files.upload(file=("catalog.json", f, "application/json"))
            resources.append({"type": "file", "file_id": catalog.id, "mount_path": "/workspace/catalog.json"})
        session = client.beta.sessions.create(
            agent={"type": "agent", "id": cfg["agent_id"], "version": cfg["agent_version"]},
            environment_id=cfg["environment_id"], title=f"Factory: {prompt.splitlines()[0][:60] if prompt else ''}",
            resources=resources,
            budget={"type": "limit", "max_list_cost": {"amount": str(int(self.budget_usd * 100)), "currency": "USD"}},
        )
        outcome = {"type": "user.define_outcome", "description": prompt,
                   "rubric": {"type": "text", "content": RUBRIC}, "max_iterations": self.rounds}
        result, log, stop = self._stream(client, session.id, outcome, started, timeout, _Tee(live))
        saved = download(client, session.id, cwd / ".factory" / "managed" / session.id, cwd)
        log.append(f"== result: {result or 'no check ran'}; saved: {', '.join(saved) or 'nothing'}")
        timed_out = stop == "timeout"
        return EngineResult(self.name, model or self.default_model, 0 if result == "satisfied" else 1, "\n".join(log),
                            round(time.monotonic() - started, 2),
                            {"session_id": session.id, "grader_result": result, "stop_reason": stop, "files": saved},
                            None, error="" if result == "satisfied" else f"grader result: {result}; stop: {stop}",
                            timed_out=timed_out, command=["claude-managed", session.id])

    def _stream(self, client, session_id, outcome, started, timeout, log=None):
        result, stop = None, "end"
        log = [] if log is None else log
        with client.beta.sessions.events.stream(session_id=session_id) as stream:
            client.beta.sessions.events.send(session_id=session_id, events=[outcome])  # stream first, then send
            for ev in stream:
                if timeout and time.monotonic() - started > timeout:
                    return result, log, "timeout"
                if ev.type == "agent.message":
                    log.append("".join(b.text for b in ev.content if b.type == "text"))
                elif ev.type in ("agent.tool_use", "agent.mcp_tool_use"):
                    log.append(f"  · {ev.name}")
                    if getattr(ev, "evaluated_permission", None) == "ask":
                        client.beta.sessions.events.send(session_id=session_id, events=[{
                            "type": "user.tool_confirmation", "tool_use_id": ev.id, "result": "allow"}])
                elif ev.type == "span.outcome_evaluation_end":
                    result = ev.result
                    log.append(f"== check {ev.iteration + 1}: {ev.result}\n{ev.explanation}")
                elif ev.type == "session.status_idle":
                    if ev.stop_reason.type != "requires_action":
                        return result, log, ev.stop_reason.type
                elif ev.type == "session.status_terminated":
                    return result, log, "terminated"
        return result, log, stop


class _Tee(list):
    """The session transcript list, mirrored line by line into the run's live log."""

    def __init__(self, live):
        super().__init__()
        self.live = live

    def append(self, text):
        super().append(text)
        if self.live:
            self.live.note(text)


def download(client, session_id, dest: Path, app_dir: Path) -> list[str]:
    """Fetch the session's outputs into dest; unpack app.tar.gz into app_dir. Returns saved file names."""
    files = []
    for _ in range(5):  # outputs are indexed a few seconds after the session goes idle
        files = list(client.beta.files.list(scope_id=session_id, betas=BETAS))
        if files:
            break
        time.sleep(2)
    dest.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        path = dest / Path(f.filename).name
        client.beta.files.download(f.id).write_to_file(path)
        saved.append(path.name)
    archive = dest / "app.tar.gz"
    if archive.exists():
        with tarfile.open(archive) as t:
            t.extractall(app_dir, filter="data")
    return saved
