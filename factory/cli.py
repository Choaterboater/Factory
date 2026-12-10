"""`factory` command line: the repo scout (scan/add/list/build/report/serve) plus the agent factory
(init, agents, engines)."""
import argparse
import json
import sys
from contextlib import closing

from . import __version__, agents, db, scanner
from .engines import chain as engine_chain, default_order, engine_status, get_engine
from .runner import BudgetExceeded, run_agent


def cmd_init(a):
    made = agents.seed()
    with closing(db.connect()) as conn:
        roster = agents.sync_db(conn)
    print(f"seeded {len(made)} agents ({', '.join(made) or 'none new'}); {len(roster)} in roster")
    print(f"database: {db.config.db_path()} (schema v{max(db.MIGRATIONS)})")


def cmd_agents_list(a):
    rows = agents.list_agents()
    status = {}
    if a.status:
        with closing(db.connect()) as conn:
            status = {r["name"]: r for r in db.list_agents(conn)}
    for ag in rows:
        st = status.get(ag.slug, {}).get("status", "") if a.status else ""
        print(f"{ag.name:<10} {ag.slug:<10} {ag.role:<38} {ag.engine}/{ag.model or '-':<10} "
              f"{len(ag.skills)} skills  {st:<8} {', '.join(ag.specialties[:5])}")
    if not rows:
        print("no agents yet: run `factory init` (or `factory agents seed`)")


def cmd_agents_show(a):
    ag = agents.find_agent(a.name)
    if a.json:
        print(json.dumps({"slug": ag.slug, "name": ag.name, "role": ag.role, "engine": ag.engine, "model": ag.model,
                          "schedule": ag.schedule, "budget_usd_month": ag.budget_usd_month, "reports_to": ag.reports_to,
                          "specialties": ag.specialties, "roles": ag.roles, "fallback": ag.fallback,
                          "skills": [s.name for s in ag.skills],
                          "path": str(ag.path), "icon": str(ag.icon_path)}, indent=2))
        return
    print(ag.persona.strip())
    print(f"\nengine: {ag.engine}  model: {ag.model}  schedule: {ag.schedule or '-'}  "
          f"budget: {ag.budget_usd_month if ag.budget_usd_month is not None else 'unlimited'}  reports to: {ag.reports_to or '-'}")
    print(f"pipeline roles: {', '.join(ag.roles) or '-'}  fallback: {' > '.join(engine_chain(ag.engine, ag.fallback))}")
    print("skills: " + (", ".join(f"{s.name}" for s in ag.skills) or "-"))
    mem = agents.top_memory(ag)
    print("memory:\n" + (mem or "  (empty)"))
    print(f"files: {ag.path}")


def cmd_agents_new(a):
    ag = agents.new_agent(a.name, a.role, [s.strip() for s in (a.specialties or "").split(",") if s.strip()],
                          job=a.job or "", engine=a.engine, model=a.model, schedule=a.schedule or "",
                          budget_usd_month=a.budget, reports_to=a.reports_to, emblem=a.emblem or "")
    with closing(db.connect()) as conn:
        agents.sync_db(conn)
    print(f"created {ag.name} at {ag.path} (icon {ag.icon_path.name})")


def cmd_agents_rename(a):
    with closing(db.connect()) as conn:
        ag = agents.rename_agent(a.old, a.new, conn=conn)
    print(f"renamed {a.old} -> {ag.name} ({ag.path})")


def cmd_agents_icon(a):
    targets = agents.list_agents() if a.name == "all" else [agents.find_agent(a.name)]
    for ag in targets:
        print(f"{ag.name}: {agents.write_icon(ag, a.provider)}")


def cmd_agents_seed(a):
    made = agents.seed(overwrite=a.force)
    print(f"seeded: {', '.join(made) or 'nothing (all present; --force rewrites)'}")


def cmd_agents_prompt(a):
    ag = agents.find_agent(a.name)
    print(agents.build_prompt(ag, a.task, a.context or "", agents.list_agents(), a.project))


def cmd_agents_run(a):
    ag = agents.find_agent(a.name)
    with closing(db.connect()) as conn:
        try:
            run, res = run_agent(conn, ag, a.task, context=a.context or "", cwd=a.cwd, engine=a.engine, model=a.model,
                                 timeout=a.timeout, project=a.project, ignore_budget=a.ignore_budget,
                                 fallback=not a.no_fallback, role=a.role)
        except BudgetExceeded as ex:
            print(ex)
            return 2
    print(res.output)
    cost = f" ${res.cost_usd:.4f}" if res.cost_usd else ""
    print(f"\n[{ag.name} run #{run['id']} task #{run['task_id']}: {res.status} via {res.engine}/{res.model} "
          f"in {res.duration_secs}s{cost}]", file=sys.stderr)
    if res.error and not res.ok:
        print(res.error, file=sys.stderr)
    return 0 if res.ok else 1


def cmd_agents_role(a):
    ag = agents.find_best_agent(a.task, a.role) if a.task else agents.agent_for_role(a.role)
    print(f"{ag.name} ({ag.slug})")


def cmd_engines(a):
    if a.engines_cmd == "setup-managed":
        from .engines import managed
        cfg = managed.setup()
        print(f"claude-managed ready: {managed.config_path()} {json.dumps(cfg)}")
        return
    print("fallback order: " + " > ".join(default_order()))
    for e in engine_status():
        state = ("ok" if e["available"] else "missing") if e["enabled"] else "off"
        roles = f" roles={','.join(e['roles'])}" if e["roles"] else ""
        print(f"{e['name']:<15} {state:<8} default model {e['default_model'] or '(cli default)':<16} {e['path'] or ''}{roles}")
    if a.test:
        res = get_engine(a.test).run("Reply with exactly: pong", timeout=180)
        print(f"{a.test}: {res.status} in {res.duration_secs}s -> {res.output[:200]!r} {res.error[:200]}")


def build_parser():
    ap = argparse.ArgumentParser(prog="factory", description="Software factory: named AI specialist agents plus a "
                                 "trending-repo scout. Data lives under FACTORY_HOME.")
    ap.add_argument("--version", action="version", version=f"factory {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    scanner.register(sub)
    sub.add_parser("init", help="seed the default agents and create factory.db").set_defaults(fn=cmd_init)
    s = sub.add_parser("engines", help="show the engine registry and fallback order (harnesses.json)")
    s.add_argument("engines_cmd", nargs="?", choices=["list", "setup-managed"], default="list",
                   help="setup-managed: create the Claude Managed Agent sandbox (needs anthropic)")
    s.add_argument("--test", metavar="ENGINE", help="send a one-line ping prompt through ENGINE")
    s.set_defaults(fn=cmd_engines)

    ag = sub.add_parser("agents", help="manage the named specialist agents").add_subparsers(dest="agents_cmd", required=True)
    s = ag.add_parser("list"); s.add_argument("--status", action="store_true", help="include live status from factory.db")
    s.set_defaults(fn=cmd_agents_list)
    s = ag.add_parser("show"); s.add_argument("name"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_agents_show)
    s = ag.add_parser("new"); s.add_argument("name"); s.add_argument("--role", required=True)
    s.add_argument("--specialties", help="comma-separated"); s.add_argument("--job")
    s.add_argument("--engine", default="claude"); s.add_argument("--model", default="opus")
    s.add_argument("--schedule", help="cron expression for the daemon"); s.add_argument("--budget", type=float)
    s.add_argument("--reports-to", default="atlas"); s.add_argument("--emblem")
    s.set_defaults(fn=cmd_agents_new)
    s = ag.add_parser("rename"); s.add_argument("old"); s.add_argument("new"); s.set_defaults(fn=cmd_agents_rename)
    s = ag.add_parser("icon", help="regenerate icon.svg (name or 'all')"); s.add_argument("name")
    s.add_argument("--provider", help="AI image provider (e.g. 'command' with FACTORY_ICON_CMD)"); s.set_defaults(fn=cmd_agents_icon)
    s = ag.add_parser("seed"); s.add_argument("--force", action="store_true"); s.set_defaults(fn=cmd_agents_seed)
    for name, fn in (("prompt", cmd_agents_prompt), ("run", cmd_agents_run)):
        s = ag.add_parser(name, help="print the built prompt" if name == "prompt" else "run a task as this agent")
        s.add_argument("name"); s.add_argument("task"); s.add_argument("--context"); s.add_argument("--project")
        if name == "run":
            s.add_argument("--engine"); s.add_argument("--model"); s.add_argument("--cwd")
            s.add_argument("--timeout", type=float, default=3600); s.add_argument("--ignore-budget", action="store_true")
            s.add_argument("--no-fallback", action="store_true", help="fail instead of trying the next engine")
            s.add_argument("--role", help="pipeline role, limits which engines may run it")
        s.set_defaults(fn=fn)
    s = ag.add_parser("role", help="which agent does a pipeline role (researcher, planner, builder, tester...)")
    s.add_argument("role"); s.add_argument("task", nargs="?", help="pick the best-matching agent for this task")
    s.set_defaults(fn=cmd_agents_role)

    # listed for --help; main() hands their arguments straight to the module's own parser
    for name, text in DELEGATED_HELP.items():
        sub.add_parser(name, help=text, add_help=False)
    return ap


DELEGATED_HELP = {
    "crm": "customers, contacts, projects, requests, time, invoices; GitHub issue sync (factory crm --help)",
    "templates": "golden-path project templates: list | verify <kind>|all (factory templates --help)",
    "new": "scaffold a project: factory new <template> [dest] --name X --customer Y",
}


def _delegate(cmd, rest):
    if cmd == "crm":
        from . import crm
        return crm.main(rest, prog="factory crm")
    from . import templates
    if cmd == "new":
        return templates.main(["new", *rest], prog="factory")
    return templates.main(rest, prog="factory templates")


def main(argv=None):
    try:  # cp1252 consoles choke on ★/emoji in listings
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in DELEGATED_HELP:
        return _delegate(argv[0], argv[1:]) or 0
    a = build_parser().parse_args(argv)
    return a.fn(a) or 0
