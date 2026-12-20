"""`factory` command line: the agent factory (init, agents, engines, daemon, serve, goal/task/tasks,
pause/resume, ideas, status, crm, templates) plus the repo scout (scan/add/list/build/report)."""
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
        cust = f"  [customers: {', '.join(ag.customers)}]" if ag.customers else ""
        print(f"{ag.name:<10} {ag.slug:<10} {ag.role:<38} {ag.engine}/{ag.model or '-':<10} "
              f"{len(ag.skills)} skills  {st:<8} {', '.join(ag.specialties[:5])}{cust}")
    if not rows:
        print("no agents yet: run `factory init` (or `factory agents seed`)")


def cmd_agents_show(a):
    ag = agents.find_agent(a.name)
    if a.json:
        print(json.dumps({"slug": ag.slug, "name": ag.name, "role": ag.role, "engine": ag.engine, "model": ag.model,
                          "schedule": ag.schedule, "budget_usd_month": ag.budget_usd_month, "reports_to": ag.reports_to,
                          "specialties": ag.specialties, "roles": ag.roles, "customers": ag.customers,
                          "fallback": ag.fallback,
                          "skills": [s.name for s in ag.skills],
                          "path": str(ag.path), "icon": str(ag.icon_path)}, indent=2))
        return
    print(ag.persona.strip())
    print(f"\nengine: {ag.engine}  model: {ag.model}  schedule: {ag.schedule or '-'}  "
          f"budget: {ag.budget_usd_month if ag.budget_usd_month is not None else 'unlimited'}  reports to: {ag.reports_to or '-'}")
    print(f"pipeline roles: {', '.join(ag.roles) or '-'}  fallback: {' > '.join(engine_chain(ag.engine, ag.fallback))}")
    print(f"customers: {', '.join(ag.customers) or '- (works for everyone)'}")
    print("skills: " + (", ".join(f"{s.name}" for s in ag.skills) or "-"))
    mem = agents.top_memory(ag)
    print("memory:\n" + (mem or "  (empty)"))
    print(f"files: {ag.path}")


def _customer_slugs(conn, refs) -> list:
    """CRM customer refs (slug, id or name) -> slugs; unknown ones are kept with a warning."""
    from . import crm
    out = []
    for ref in agents.customer_slugs(",".join(refs or ())):
        try:
            out.append(crm.get_customer(conn, ref)["slug"])
        except crm.NotFound:
            print(f"warning: no CRM customer {ref!r} yet (add it with `factory crm customer add`)", file=sys.stderr)
            out.append(ref)
    return agents.customer_slugs(out)


def cmd_agents_new(a):
    from . import state
    with closing(state.open_db()) as conn:
        customers = _customer_slugs(conn, a.customer)
        ag = agents.new_agent(a.name, a.role, [s.strip() for s in (a.specialties or "").split(",") if s.strip()],
                              job=a.job or "", engine=a.engine, model=a.model, schedule=a.schedule or "",
                              budget_usd_month=a.budget, reports_to=a.reports_to, emblem=a.emblem or "",
                              roles=[r.strip() for r in (a.roles or "").split(",") if r.strip()], customers=customers,
                              effort=a.effort or "")
        agents.sync_db(conn)
    print(f"created {ag.name} at {ag.path} (icon {ag.icon_path.name})"
          + (f", dedicated to {', '.join(ag.customers)}" if ag.customers else ""))


def cmd_agents_assign(a):
    from . import state
    ag = agents.find_agent(a.name)
    with closing(state.open_db()) as conn:
        picked = _customer_slugs(conn, a.customers)
        if a.agents_cmd == "unassign":
            new = [c for c in ag.customers if c not in picked]
        else:
            new = ag.customers + [c for c in picked if c not in ag.customers]
        ag = agents.update_agent(ag.slug, conn=conn, customers=new)
        state.event(conn, f"{ag.name} now looks after: {', '.join(ag.customers) or 'everyone'}", kind="agent",
                    agent=ag.slug)
    print(f"{ag.name}: customers = {', '.join(ag.customers) or '- (works for everyone)'}")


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
    if a.task or a.customer:
        ag = agents.find_best_agent(a.task or "", a.role, customer=a.customer)
    else:
        ag = agents.agent_for_role(a.role)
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


def cmd_serve(a):
    from .web.app import serve
    print(f"factory dashboard: http://{a.host}:{a.port} (Ctrl+C to stop)")
    serve(host=a.host, port=a.port, reload=a.reload)


def cmd_goal(a):
    from . import state, taskq
    with closing(state.open_db()) as conn:
        tid = taskq.add_goal(conn, a.goal, customer=a.customer, project=a.project, template=a.template,
                             priority=a.priority)
    print(f"goal #{tid} queued; the daemon's assembly line picks it up (Atlas plans it first)")


def cmd_task(a):
    from . import state, taskq
    with closing(state.open_db()) as conn:
        extra = {"customer": _customer_slugs(conn, [a.customer])[0]} if a.customer else {}
        tid = taskq.add(conn, a.title, a.body or "", agent=a.agent, priority=a.priority, depends_on=a.after or (),
                        **extra)
    print(f"task #{tid} queued" + (f" for {a.agent}" if a.agent else "")
          + (f" (customer {extra['customer']})" if extra else ""))


def cmd_tasks(a):
    from . import state, taskq
    with closing(state.open_db()) as conn:
        cols = taskq.board(conn, limit=a.limit)
    for key, label in taskq.BOARD:
        if key == "done" and not a.all:
            continue
        print(f"== {label} ({len(cols[key])})")
        for t in cols[key]:
            print(f"  #{t['id']:<5} p{t['priority']:<3} {t.get('agent') or '-':<10} {t['title'][:90]}")


def cmd_pause(a):
    from . import state
    with closing(state.open_db()) as conn:
        state.set_paused(conn, a.cmd == "pause", who="cli")
    print("all agents paused (factory resume to continue)" if a.cmd == "pause" else "agents resumed")


def cmd_ideas(a):
    from . import state
    with closing(state.open_db()) as conn:
        if a.text:
            iid = state.add_idea(conn, " ".join(a.text))
            print(f"idea #{iid} filed" if iid else "already on file")
            return
        for i in state.list_ideas(conn, status=a.status):
            print(f"#{i['id']:<5} {i['status']:<10} {i['source']:<8} {i['text'][:100]}")


def cmd_status(a):
    from . import state, taskq
    with closing(state.open_db()) as conn:
        agents.sync_db(conn)
        beat = state.get(conn, "daemon:heartbeat")
        cols = taskq.board(conn)
        print(f"daemon heartbeat: {beat or 'never (run `factory daemon`)'}   paused: {state.paused(conn)}")
        print("queue: " + "  ".join(f"{label.lower()} {len(cols[k])}" for k, label in taskq.BOARD))
        for r in db.list_agents(conn):
            print(f"  {r['name']:<10} {r.get('status') or 'idle':<9} {(r.get('status_detail') or '')[:80]}")


def cmd_chat(a):
    """Talk to an agent: queues a chat turn (the daemon answers it); --wait prints the reply."""
    import time
    from . import collab, state
    ag = agents.find_agent(a.name)
    with closing(state.open_db()) as conn:
        agents.sync_db(conn)
        if not a.text:
            for m in collab.thread(conn, ag.slug, limit=a.limit):
                if collab.YOU in (m["sender"], m["recipient"]) and m["kind"] == "chat":
                    who = "you" if m["sender"] == collab.YOU else ag.name
                    print(f"[{m['created_at'][:16]}] {who}: {m['body']}\n")
            return 0
        mid, tid = collab.chat(conn, ag.slug, " ".join(a.text))
        print(f"sent to {ag.name} (chat task #{tid})", file=sys.stderr)
        if not a.wait:
            return 0
        deadline = time.monotonic() + a.wait
        while time.monotonic() < deadline:
            r = conn.execute("SELECT * FROM messages WHERE sender = ? AND recipient = ? AND id > ? AND kind = 'chat' "
                             "ORDER BY id LIMIT 1", (ag.slug, collab.YOU, mid)).fetchone()
            if r:
                collab.mark_read(conn, [r["id"]])
                print(r["body"])
                return 0
            time.sleep(2)
    print(f"no reply within {a.wait:.0f}s (is `factory daemon` running?)", file=sys.stderr)
    return 1


def cmd_inbox(a):
    from . import collab, state
    who = collab.YOU if a.name in ("you", "me") else agents.find_agent(a.name).slug
    with closing(state.open_db()) as conn:
        rows = (collab.thread(conn, who, limit=a.limit) if a.all else collab.inbox(conn, who))
        rows = [m for m in rows if m["recipient"] == who]
        for m in rows:
            mark = " " if m.get("read_at") else "*"
            print(f"{mark}#{m['id']:<5} {m['created_at'][:16]} {m['kind']:<8} from {m['sender']:<10} "
                  f"{' '.join(m['body'].split())[:140]}")
        if not rows:
            print("inbox empty")


def cmd_msg(a):
    from . import collab, state
    to = agents.find_agent(a.name)
    sender = collab.YOU if a.sender in ("you", "me") else agents.find_agent(a.sender).slug
    with closing(state.open_db()) as conn:
        mid = collab.send(conn, sender, to.slug, " ".join(a.text))
    print(f"message #{mid} left in {to.name}'s inbox (read on its next run)")


def cmd_agents_set(a):
    from . import state
    fields = {k: v for k, v in (("effort", a.effort), ("model", a.model), ("engine", a.engine)) if v is not None}
    if not fields:
        print("nothing to change (use --effort/--model/--engine)")
        return 1
    with closing(state.open_db()) as conn:
        ag = agents.update_agent(agents.find_agent(a.name).slug, conn=conn, **fields)
    print(f"{ag.name}: engine {ag.engine}, model {ag.model or '-'}, effort {ag.effort or 'default'}")


def cmd_ship(a):
    """Open the pull request for a build that finished without one (uses this shell's GitHub login)."""
    from . import pipeline, state
    with closing(state.open_db()) as conn:
        try:
            b = pipeline.reship(conn, a.build, force=a.force)
        except pipeline.PipelineError as ex:
            print(ex, file=sys.stderr)
            return 1
    print(f"build #{b['id']}: {b['status']} {b.get('pr_url') or b.get('error') or ''}")
    return 0 if b.get("pr_url") else 1


def cmd_ship_audit(a):
    """The ship-gap-audit checklist for every built build; exit 1 when a person has to act."""
    from . import shipaudit, state
    with closing(state.open_db()) as conn:
        result = shipaudit.audit(conn)
    print(json.dumps(result, indent=2) if a.json else shipaudit.format_report(result))
    return 1 if result["needs_person"] else 0


def cmd_retry(a):
    """Put a failed build back on the line: finished steps are skipped, the fix rounds start over."""
    from . import collab, pipeline, state
    with closing(state.open_db()) as conn:
        try:
            tid = pipeline.retry(conn, a.build)
        except pipeline.PipelineError as ex:
            print(ex, file=sys.stderr)
            return 1
        collab.wake(conn)
    print(f"build #{a.build} is back on the queue as task #{tid}")


def build_parser():
    ap = argparse.ArgumentParser(prog="factory", description="Software factory: named AI specialist agents plus a "
                                 "trending-repo scout. Data lives under FACTORY_HOME.")
    ap.add_argument("--version", action="version", version=f"factory {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    scanner.register(sub, include_serve=False)
    sub.add_parser("init", help="seed the default agents and create factory.db").set_defaults(fn=cmd_init)
    s = sub.add_parser("serve", help="the web dashboard (FastAPI + htmx) on http://127.0.0.1:8765")
    s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8765)
    s.add_argument("--reload", action="store_true", help="auto-reload on code changes (development)")
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("goal", help="queue a whole job for the assembly line (Atlas plans it)")
    s.add_argument("goal"); s.add_argument("--customer"); s.add_argument("--project", help="project name")
    s.add_argument("--template", help="template kind, e.g. mcp-python (default: guessed)")
    s.add_argument("--priority", type=int, default=5); s.set_defaults(fn=cmd_goal)
    s = sub.add_parser("ship", help="open the pull request for a build that finished without one")
    s.add_argument("build", type=int)
    s.add_argument("--force", action="store_true", help="skip the ship audit (conflicts with main, dirty worktree)")
    s.set_defaults(fn=cmd_ship)
    s = sub.add_parser("ship-audit", help="for every built build: ahead/behind main, dirty worktree, merge conflicts, "
                       "same-branch builds, PR and gh login; exit 1 when a person has to act")
    s.add_argument("--json", action="store_true", help="print the audit as JSON")
    s.set_defaults(fn=cmd_ship_audit)
    s = sub.add_parser("retry", help="put a failed build back on the line")
    s.add_argument("build", type=int); s.set_defaults(fn=cmd_retry)
    s = sub.add_parser("task", help="queue a single task for one agent")
    s.add_argument("title"); s.add_argument("--body"); s.add_argument("--agent")
    s.add_argument("--customer", help="CRM customer: routes to that customer's own agent when there is one")
    s.add_argument("--priority", type=int, default=0)
    s.add_argument("--after", type=int, action="append", help="task id this one waits for (repeatable)")
    s.set_defaults(fn=cmd_task)
    s = sub.add_parser("tasks", help="the task board"); s.add_argument("--all", action="store_true")
    s.add_argument("--limit", type=int, default=60); s.set_defaults(fn=cmd_tasks)
    sub.add_parser("pause", help="pause every agent").set_defaults(fn=cmd_pause)
    sub.add_parser("resume", help="resume every agent").set_defaults(fn=cmd_pause)
    s = sub.add_parser("ideas", help="list ideas, or file one: factory ideas some idea text")
    s.add_argument("text", nargs="*"); s.add_argument("--status"); s.set_defaults(fn=cmd_ideas)
    sub.add_parser("status", help="daemon heartbeat, queue and live agent status").set_defaults(fn=cmd_status)
    s = sub.add_parser("chat", help="chat with an agent (no text: show the conversation)")
    s.add_argument("name"); s.add_argument("text", nargs="*")
    s.add_argument("--wait", type=float, nargs="?", const=600, default=0, help="wait for the reply (seconds)")
    s.add_argument("--limit", type=int, default=30); s.set_defaults(fn=cmd_chat)
    s = sub.add_parser("inbox", help="an agent's unread messages ('you' for replies to you)")
    s.add_argument("name"); s.add_argument("--all", action="store_true"); s.add_argument("--limit", type=int, default=40)
    s.set_defaults(fn=cmd_inbox)
    s = sub.add_parser("msg", help="leave a message in an agent's inbox")
    s.add_argument("name"); s.add_argument("text", nargs="+"); s.add_argument("--from", dest="sender", default="you")
    s.set_defaults(fn=cmd_msg)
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
    s.add_argument("--effort", choices=agents.EFFORTS, help="reasoning effort (default: the engine's own)")
    s.add_argument("--schedule", help="cron expression for the daemon"); s.add_argument("--budget", type=float)
    s.add_argument("--reports-to", default="atlas"); s.add_argument("--emblem")
    s.add_argument("--roles", help="comma-separated pipeline roles (builder, reviewer, fixer...)")
    s.add_argument("--customer", action="append",
                   help="dedicate the agent to a CRM customer (repeatable or comma-separated); it gets that "
                        "customer's work first and its scheduled check-ins review that customer's CRM")
    s.set_defaults(fn=cmd_agents_new)
    s = ag.add_parser("set", help="change an agent's engine, model or effort")
    s.add_argument("name"); s.add_argument("--engine"); s.add_argument("--model")
    s.add_argument("--effort", choices=[*agents.EFFORTS, "default"])
    s.set_defaults(fn=cmd_agents_set)
    for name, text in (("assign", "dedicate an agent to CRM customers"), ("unassign", "remove customers from an agent")):
        s = ag.add_parser(name, help=text); s.add_argument("name"); s.add_argument("customers", nargs="+")
        s.set_defaults(fn=cmd_agents_assign)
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
    s.add_argument("--customer", help="as routed for this CRM customer")
    s.set_defaults(fn=cmd_agents_role)

    # listed for --help; main() hands their arguments straight to the module's own parser
    for name, text in DELEGATED_HELP.items():
        sub.add_parser(name, help=text, add_help=False)
    return ap


DELEGATED_HELP = {
    "crm": "customers, contacts, projects, requests, time, invoices; GitHub issue sync (factory crm --help)",
    "templates": "golden-path project templates: list | verify <kind>|all (factory templates --help)",
    "new": "scaffold a project: factory new <template> [dest] --name X --customer Y",
    "daemon": "run the agents forever: heartbeats, cron schedules, task queue (factory daemon --help)",
    "research": "last-30-days discussion on a topic from Reddit/HN/X/GitHub/... (factory research --help)",
}


def _delegate(cmd, rest):
    if cmd == "daemon":
        from . import daemon
        return daemon.main(rest)
    if cmd == "research":
        from . import research
        return research.main(rest)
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
