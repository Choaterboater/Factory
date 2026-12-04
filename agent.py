#!/usr/bin/env python3
"""App factory agent: describe an app, a Claude agent builds and tests it in Anthropic's sandbox, you get the code.

  python3 agent.py setup                         # once: create the sandbox environment and the agent (saved to agent.json)
  python3 agent.py build "a pomodoro timer web app with stats" [--budget 10] [--rounds 5]
                                                 # build an app into apps/<name>/

The agent sees registry.json (trending GitHub repos from factory.py) and may build on one of them.
Needs Anthropic credentials: `ant auth login`, or set ANTHROPIC_API_KEY.
"""
import argparse, json, sys, tarfile, time
from pathlib import Path

import anthropic

from factory import slug

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "agent.json"
APPS = HERE / "apps"
OUT = "/mnt/session/outputs"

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

RUBRIC = f"""# App rubric (starter: tune the criteria)
- {OUT}/app.tar.gz exists and unpacks to the app's source
- {OUT}/README.md says what the app does and gives the exact install, run and test commands
- Every feature named in the request is implemented, none stubbed or marked TODO
- The app has automated tests that cover its main features
- The test command was run in the sandbox and passed, and the output shows it
- The build or start command was run in the sandbox and succeeded
- No secrets, API keys or personal data are in the code
- If a trending repo was used, the README names it and its license
"""


def cmd_setup(client, a):
    if CONFIG.exists():
        print(f"already set up: {CONFIG} (delete it to create a new agent)")
        return
    env = client.beta.environments.create(
        name="app-factory",
        config={"type": "cloud", "networking": {
            "type": "limited", "allow_package_managers": True, "allow_mcp_servers": False,
            "allowed_hosts": ["github.com", "codeload.github.com", "objects.githubusercontent.com"]}},
    )
    agent = client.beta.agents.create(
        name="App Factory",
        model="claude-opus-5-5",
        system=SYSTEM,
        tools=[{
            "type": "agent_toolset_20260401",
            "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
            # web search/fetch off: the job is building, and packages + github.com are reachable without them
            "configs": [{"name": "web_fetch", "enabled": False}, {"name": "web_search", "enabled": False}],
        }],
    )
    CONFIG.write_text(json.dumps({"environment_id": env.id, "agent_id": agent.id, "agent_version": agent.version}, indent=2) + "\n")
    print(f"environment {env.id}\nagent {agent.id} v{agent.version}\nsaved {CONFIG}")


def approve(event):
    """A sandbox action the auto policy could not decide: ask the person at the terminal; deny when nobody is there."""
    if not sys.stdin.isatty():
        return False
    return input(f"\n  allow {event.name} {json.dumps(event.input)[:300]}? [y/N] ").strip().lower() == "y"


def run(client, session_id, outcome):
    """Stream the session from first event to idle, printing progress. Returns the last outcome result."""
    result = None
    with client.beta.sessions.events.stream(session_id=session_id) as stream:
        client.beta.sessions.events.send(session_id=session_id, events=[outcome])  # stream first, then send
        for ev in stream:
            if ev.type == "agent.message":
                print("".join(b.text for b in ev.content if b.type == "text"), flush=True)
            elif ev.type in ("agent.tool_use", "agent.mcp_tool_use"):
                print(f"  · {ev.name}", flush=True)
                if getattr(ev, "evaluated_permission", None) == "ask":
                    client.beta.sessions.events.send(session_id=session_id, events=[{
                        "type": "user.tool_confirmation", "tool_use_id": ev.id,
                        "result": "allow" if approve(ev) else "deny"}])
            elif ev.type == "span.outcome_evaluation_end":
                result = ev.result
                print(f"\n== check {ev.iteration + 1}: {ev.result}\n{ev.explanation}\n", flush=True)
            elif ev.type == "session.status_idle":
                if ev.stop_reason.type == "budget_reached":
                    print("\n== stopped: budget reached (raise --budget and build again)")
                    return result
                if ev.stop_reason.type != "requires_action":
                    return result
            elif ev.type == "session.status_terminated":
                return result
    return result


def download(client, session_id, dest):
    """Fetch the session's outputs into dest; unpack app.tar.gz into dest/app. Returns the saved file names."""
    files = []
    for _ in range(5):  # outputs are indexed a few seconds after the session goes idle
        files = list(client.beta.files.list(scope_id=session_id, betas=["managed-agents-2026-04-01"]))
        if files:
            break
        time.sleep(2)
    dest.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        path = dest / Path(f.filename).name  # basename only: the agent does not choose where files land here
        client.beta.files.download(f.id).write_to_file(path)
        saved.append(path.name)
    archive = dest / "app.tar.gz"
    if archive.exists():
        with tarfile.open(archive) as t:
            t.extractall(dest / "app", filter="data")  # "data" refuses absolute paths, .. and links out of dest
    return saved


def cmd_build(client, a):
    if not CONFIG.exists():
        sys.exit("run `python3 agent.py setup` first")
    cfg = json.loads(CONFIG.read_text())
    resources = []
    if (HERE / "registry.json").exists():
        with open(HERE / "registry.json", "rb") as f:
            catalog = client.beta.files.upload(file=("catalog.json", f, "application/json"))
        resources.append({"type": "file", "file_id": catalog.id, "mount_path": "/workspace/catalog.json"})
    session = client.beta.sessions.create(
        agent={"type": "agent", "id": cfg["agent_id"], "version": cfg["agent_version"]},
        environment_id=cfg["environment_id"],
        title=f"App: {a.description[:60]}",
        resources=resources,
        budget={"type": "limit", "max_list_cost": {"amount": str(a.budget * 100), "currency": "USD"}},
    )
    print(f"session {session.id}\nwatch: https://platform.claude.com/workspaces/default/sessions/{session.id}\n")
    result = run(client, session.id, {
        "type": "user.define_outcome", "description": f"Build this app: {a.description}",
        "rubric": {"type": "text", "content": RUBRIC}, "max_iterations": a.rounds})
    dest = Path(a.out) if a.out else APPS / slug(a.description)
    saved = download(client, session.id, dest)
    (dest / "STATUS.md").write_text(f"{'PASS' if result == 'satisfied' else 'FAIL'}\ngrader result: {result}\nsession: {session.id}\n")
    print(f"== result: {result or 'no check ran'}\n== saved to {dest}: {', '.join(saved) or 'nothing'}")
    if result != "satisfied":
        sys.exit(1)


def main(argv=None, client=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").set_defaults(fn=cmd_setup)
    s = sub.add_parser("build"); s.add_argument("description")
    s.add_argument("--budget", type=int, default=10, help="max spend for this build, in US dollars (default 10)")
    s.add_argument("--rounds", type=int, default=5, help="max fix-and-recheck rounds, 1-20 (default 5)")
    s.add_argument("--out", help="folder to save the app in (default apps/<name>)")
    s.set_defaults(fn=cmd_build)
    a = ap.parse_args(argv)
    if a.cmd == "build" and not (a.budget > 0 and 1 <= a.rounds <= 20):
        ap.error("--budget must be > 0 and --rounds 1-20")
    a.fn(client or anthropic.Anthropic(), a)


if __name__ == "__main__":
    main()
