"""The factory dashboard: agents, task board, customers, pipeline, builds, live log, trending, ideas, usage.

Server-rendered Jinja pages; htmx refreshes the live bits (agent status, board) and /events streams the
log over SSE. Every handler opens its own SQLite connection (WAL), so the dashboard reads while the daemon
writes. Binds to 127.0.0.1 by default; there is no auth - it is your own machine."""
import asyncio
import datetime as dt
import json
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import __version__, agents, collab, crm, db, flash, learning, live, pipeline, scanner, state, taskq, usage
from ..engines import engine_status

HERE = Path(__file__).parent
STATUS_LABEL = {"idle": "Idle", "thinking": "Thinking", "working": "Working", "waiting": "Waiting",
                "paused": "Paused", "error": "Error", "offline": "Offline"}
# Priority is a plain integer (higher runs first); these are the named levels the forms offer.
PRIORITIES = (("Low", 0), ("Normal", 5), ("High", 10), ("Urgent", 50))
MODEL_SUGGESTIONS = ("opus", "sonnet", "haiku", "claude-opus-5-5", "claude-sonnet-5-5", "gpt-6.2-sol", "gpt-6.2-astra",
                     "local/qwen4-35b-a3b")


def _conn():
    return closing(state.open_db())


def ago(ts):
    t = state.parse_ts(ts) if isinstance(ts, str) else ts
    if not t:
        return "-"
    s = int((dt.datetime.now(dt.timezone.utc) - t).total_seconds())
    if s < 0:
        return "in " + ago_secs(-s)
    return ago_secs(s) + " ago"


def ago_secs(s):
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n:
            return f"{s // n}{unit}"
    return f"{s}s"


def pct(v):
    return "-" if v is None else f"{round(v * 100)}%"


def money(cents, currency="USD"):
    return crm.format_money(cents or 0, currency)


def as_json(v):
    return json.dumps(v, indent=2, default=str)


def prio(n):
    """The named level a priority number falls in (Chat turns sit far above Urgent)."""
    n = n or 0
    return next((name for name, floor in reversed(PRIORITIES) if n >= floor), "Low")


templates_env = Jinja2Templates(directory=str(HERE / "templates"))
templates_env.env.filters.update(ago=ago, pct=pct, money=money, tojson_pretty=as_json, prio=prio)
templates_env.env.globals.update(STATUS_LABEL=STATUS_LABEL, version=__version__, PRIORITIES=PRIORITIES,
                                 EFFORTS=agents.EFFORTS, MODELS=MODEL_SUGGESTIONS)


def roster(conn) -> list[dict]:
    """Agent files + live DB status + scorecard + current task, ready for templates."""
    files = agents.sync_db(conn)
    rows = {r["name"]: r for r in db.list_agents(conn)}
    cards = learning.scorecards(conn, files)
    running = {}
    for t in conn.execute("SELECT id, title, agent, parent_id FROM tasks WHERE status = 'running' ORDER BY id"):
        running[t["agent"]] = dict(t)
    live_run = {r["agent"]: r["id"] for r in conn.execute(
        "SELECT agent, MAX(id) AS id FROM runs WHERE status = 'running' GROUP BY agent")}
    unread = collab.unread_counts(conn)
    paused = state.paused(conn)
    out = []
    for a in files:
        row = rows.get(a.slug, {})
        status = "paused" if paused and row.get("status", "idle") == "idle" else row.get("status", "idle")
        out.append({"slug": a.slug, "name": a.name, "role": a.role, "engine": a.engine, "model": a.model or "",
                    "effort": a.effort or "", "schedule": a.schedule, "specialties": a.specialties,
                    "roles": a.roles, "customers": a.customers, "status": status,
                    "detail": row.get("status_detail", ""), "heartbeat": row.get("last_heartbeat"),
                    "spent": row.get("spent_usd_month") or 0, "budget": a.budget_usd_month,
                    "card": cards.get(a.slug, {}), "task": running.get(a.slug), "run": live_run.get(a.slug),
                    "unread": unread.get(a.slug, 0), "agent": a})
    return out


def github_auth(conn) -> dict:
    """kv github:auth as {"ok", "checked"} for /api/status. Missing key or field -> None; detail is left out."""
    auth = state.get(conn, "github:auth")
    auth = auth if isinstance(auth, dict) else {}
    return {"ok": auth.get("ok"), "checked": auth.get("checked")}


def unshipped_count(conn) -> int:
    """Unshipped builds still waiting on someone, in the window the daemon reships from (newest 20). A row
    counts only if no newer build (any status) has the same branch; rows with no branch count once each."""
    latest = {r[0]: r[1] for r in conn.execute(
        "SELECT branch, MAX(id) FROM builds WHERE branch IS NOT NULL GROUP BY branch")}
    return sum(1 for b in state.list_builds(conn, limit=20, status="unshipped")
               if b["branch"] is None or latest.get(b["branch"]) == b["id"])


def chat_view(conn, slug) -> dict:
    """The operator <-> agent conversation plus what the agent is doing right now, for the chat window.
    Viewing the thread marks the agent's replies as read."""
    msgs = [m for m in collab.thread(conn, slug, limit=120)
            if m["kind"] == "chat" and collab.YOU in (m["sender"], m["recipient"])]
    collab.mark_read(conn, [m["id"] for m in msgs if m["recipient"] == collab.YOU and not m["read_at"]])
    pending = conn.execute("SELECT id, status FROM tasks WHERE agent = ? AND status IN ('queued', 'running') AND "
                           "json_extract(meta, '$.kind') = 'chat' ORDER BY id DESC LIMIT 1", (slug,)).fetchone()
    typing = None
    if pending:
        run = conn.execute("SELECT id FROM runs WHERE task_id = ? AND status = 'running' ORDER BY id DESC LIMIT 1",
                           (pending["id"],)).fetchone()
        typing = {"task": pending["id"], "status": pending["status"], "run": run["id"] if run else None,
                  "doing": live.last(run["id"]) if run else ""}
    return {"msgs": msgs, "typing": typing, "slug": slug}


def live_view(conn, rid, lines=300) -> dict:
    r = db.get_run(conn, rid) if rid else None
    return {"r": r, "rows": live.rows(rid, lines) if r else [], "lines": lines}


CUSTOMER_AGENT_KINDS = {
    "account": {"role": "Account manager", "roles": [], "schedule": "0 9 * * 1-5",
                "specialties": ["customer follow-up", "requests", "billing"],
                "job": "Keep track of {name}: open requests, projects, time and invoices. Every weekday morning, "
                       "review their CRM record and note what needs attention."},
    "builder": {"role": "Builder", "roles": ["builder", "fixer"], "schedule": "",
                "specialties": ["apps", "apis", "scripts", "mcp servers"],
                "job": "Build and fix everything the factory makes for {name}, learning their codebase and "
                       "preferences as you go."},
}


def customer_agent(conn, c, f) -> None:
    """Customer page actions: hire a dedicated agent, or assign/unassign an existing one."""
    action = f.get("action") or "assign"
    if action == "hire":
        kind = CUSTOMER_AGENT_KINDS.get(f.get("kind") or "account", CUSTOMER_AGENT_KINDS["account"])
        a = agents.new_agent(f["name"], kind["role"], kind["specialties"], job=kind["job"].format(name=c["name"]),
                             schedule=kind["schedule"], roles=kind["roles"], customers=[c["slug"]])
        agents.sync_db(conn)
        state.event(conn, f"{a.name} joined the factory to look after {c['name']}", kind="agent", agent=a.slug)
        return
    a = agents.find_agent(f["agent"])
    new = ([x for x in a.customers if x != c["slug"]] if action == "unassign"
           else a.customers + ([c["slug"]] if c["slug"] not in a.customers else []))
    agents.update_agent(a.slug, conn=conn, customers=new)
    state.event(conn, f"{a.name} {'no longer looks' if action == 'unassign' else 'now looks'} after {c['name']}",
                kind="agent", agent=a.slug)


def page(request, name, **ctx):
    with _conn() as conn:
        ctx.setdefault("paused", state.paused(conn))
        ctx.setdefault("heartbeat", state.get(conn, "daemon:heartbeat"))
        ctx.setdefault("gh_auth", state.get(conn, "github:auth"))
    ctx["request"] = request
    ctx["nav"] = name.split(".")[0]
    return templates_env.TemplateResponse(request, name, ctx)


def back(request, fallback="/"):
    return RedirectResponse(request.headers.get("referer") or fallback, status_code=303)


async def form(request) -> dict:
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in (await request.form()).items()}


def create_app() -> FastAPI:
    app = FastAPI(title="Factory", version=__version__, docs_url="/api/docs")
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    @app.exception_handler(KeyError)
    async def not_found(request, exc):
        return HTMLResponse(f"<h1>Not found</h1><p>{exc}</p>", status_code=404)

    @app.exception_handler(ValueError)
    async def bad_input(request, exc):
        return HTMLResponse(f"<h1>Bad input</h1><p>{exc}</p><p><a href='javascript:history.back()'>back</a></p>",
                            status_code=400)

    # --- overview + live partials --------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        with _conn() as conn:
            board = taskq.board(conn, limit=8)
            return page(request, "home.html", agents=roster(conn), board=board, columns=taskq.BOARD,
                        builds=state.list_builds(conn, limit=6), events=state.events(conn, limit=25),
                        use=usage.summary(conn, days=30), ideas=state.list_ideas(conn, status="new")[:5],
                        requests=[r for r in crm.list_requests(conn) if r["status"] != "delivered"][:8])

    @app.get("/partials/agents", response_class=HTMLResponse)
    def partial_agents(request: Request, compact: int = 0):
        with _conn() as conn:
            return templates_env.TemplateResponse(request, "_agent_grid.html",
                                                  {"agents": roster(conn), "compact": compact})

    @app.get("/partials/side-agents", response_class=HTMLResponse)
    def partial_side_agents(request: Request, current: str = ""):
        with _conn() as conn:
            return templates_env.TemplateResponse(request, "_side_agents.html",
                                                  {"agents": roster(conn), "current": current})

    @app.get("/partials/board", response_class=HTMLResponse)
    def partial_board(request: Request):
        with _conn() as conn:
            return templates_env.TemplateResponse(request, "_board.html", {
                "board": taskq.board(conn), "columns": taskq.BOARD, "icons": True})

    @app.get("/api/status")
    def api_status():
        with _conn() as conn:
            return {"version": __version__, "paused": state.paused(conn),
                    "heartbeat": state.get(conn, "daemon:heartbeat"),
                    "agents": [{k: v for k, v in a.items() if k != "agent"} for a in roster(conn)],
                    "board": {k: len(v) for k, v in taskq.board(conn).items()},
                    "limited": usage.summary(conn)["limited"],
                    "github": github_auth(conn), "unshipped": unshipped_count(conn)}

    @app.post("/pause")
    def pause(request: Request):
        with _conn() as conn:
            state.set_paused(conn, True, "dashboard")
        return back(request)

    @app.post("/resume")
    def resume(request: Request):
        with _conn() as conn:
            state.set_paused(conn, False, "dashboard")
        return back(request)

    # --- agents --------------------------------------------------------------------------------

    @app.get("/agents", response_class=HTMLResponse)
    def agents_page(request: Request):
        with _conn() as conn:
            return page(request, "agents.html", agents=roster(conn), engines=engine_status(),
                        customers=crm.list_customers(conn))

    @app.get("/agents/{slug}/icon.svg")
    def agent_icon(slug: str):
        a = agents.find_agent(slug)
        if not a.icon_path.exists():
            agents.write_icon(a)
        return FileResponse(a.icon_path, media_type="image/svg+xml", headers={"Cache-Control": "no-cache"})

    @app.get("/agents/{slug}", response_class=HTMLResponse)
    def agent_page(request: Request, slug: str):
        a = agents.find_agent(slug)
        with _conn() as conn:
            me = next(r for r in roster(conn) if r["slug"] == a.slug)
            return page(request, "agent.html", a=a, me=me, card=learning.scorecard(conn, a.slug),
                        chat=chat_view(conn, a.slug), now=live_view(conn, me["run"], 120) if me["run"] else None,
                        runs=db.list_runs(conn, agent=a.slug, limit=12),
                        tasks=db.list_tasks(conn, agent=a.slug, limit=20),
                        lessons=learning.lessons_for(conn, a.slug, limit=30),
                        events=[e for e in state.events(conn, limit=400) if e.get("agent") == a.slug][-30:],
                        engines=[e["name"] for e in engine_status()], all_agents=agents.list_agents(),
                        customers=crm.list_customers(conn))

    @app.post("/agents")
    async def agent_create(request: Request):
        f = await form(request)
        specs = [s.strip() for s in f.get("specialties", "").split(",") if s.strip()]
        a = agents.new_agent(f["name"], f.get("role") or "Specialist", specs, job=f.get("job", ""),
                             engine=f.get("engine") or "claude", model=f.get("model") or "opus",
                             schedule=f.get("schedule", ""), reports_to=f.get("reports_to") or "atlas",
                             emblem=f.get("emblem", ""),
                             roles=[r.strip() for r in f.get("roles", "").split(",") if r.strip()],
                             customers=f.get("customers", ""), effort=f.get("effort", ""))
        with _conn() as conn:
            agents.sync_db(conn)
            state.event(conn, f"{a.name} joined the factory", kind="agent", agent=a.slug)
        return RedirectResponse(f"/agents/{a.slug}", status_code=303)

    @app.post("/agents/{slug}")
    async def agent_edit(request: Request, slug: str):
        f = await form(request)
        fields = {k: f[k] for k in ("role", "engine", "model", "effort", "schedule", "reports_to") if k in f}
        if "specialties" in f:
            fields["specialties"] = [s.strip() for s in f["specialties"].split(",") if s.strip()]
        if "roles" in f:
            fields["roles"] = [s.strip() for s in f["roles"].split(",") if s.strip()]
        if "customers" in f:
            fields["customers"] = f["customers"]
        if "budget" in f:
            fields["budget_usd_month"] = float(f["budget"]) if f["budget"] else None
        with _conn() as conn:
            a = agents.update_agent(slug, persona=f.get("persona"), memory=f.get("memory"), conn=conn, **fields)
            if f.get("name") and f["name"] != a.name:
                a = agents.rename_agent(a.slug, f["name"], conn=conn)
            state.event(conn, f"{a.name} was edited", kind="agent", agent=a.slug)
        return RedirectResponse(f"/agents/{a.slug}", status_code=303)

    @app.post("/agents/{slug}/icon")
    def agent_regen_icon(request: Request, slug: str):
        agents.write_icon(agents.find_agent(slug))
        return back(request, f"/agents/{slug}")

    @app.post("/agents/{slug}/run")
    async def agent_assign(request: Request, slug: str):
        f = await form(request)
        a = agents.find_agent(slug)
        with _conn() as conn:
            tid = taskq.add(conn, f["title"], f.get("body", ""), agent=a.slug, priority=int(f.get("priority") or 0),
                            source="dashboard")
            collab.wake(conn)
        return RedirectResponse(f"/tasks/{tid}", status_code=303)

    @app.post("/agents/{slug}/chat", response_class=HTMLResponse)
    async def agent_chat(request: Request, slug: str):
        f = await form(request)
        a = agents.find_agent(slug)
        with _conn() as conn:
            if f.get("text", "").strip():
                collab.chat(conn, a.slug, f["text"])
            if "hx-request" not in request.headers:
                return RedirectResponse(f"/agents/{a.slug}", status_code=303)
            return templates_env.TemplateResponse(request, "_thread.html", chat_view(conn, a.slug))

    @app.get("/agents/{slug}/thread", response_class=HTMLResponse)
    def agent_thread(request: Request, slug: str):
        a = agents.find_agent(slug)
        with _conn() as conn:
            return templates_env.TemplateResponse(request, "_thread.html", chat_view(conn, a.slug))

    @app.get("/api/agents/{slug}/thread")
    def api_thread(slug: str, after: int = 0):
        a = agents.find_agent(slug)
        with _conn() as conn:
            return {"messages": collab.thread(conn, a.slug, after=after)}

    # --- tasks ---------------------------------------------------------------------------------

    @app.get("/tasks", response_class=HTMLResponse)
    def tasks_page(request: Request):
        with _conn() as conn:
            return page(request, "tasks.html", board=taskq.board(conn), columns=taskq.BOARD,
                        agents=roster(conn), customers=crm.list_customers(conn), kinds=crm.PROJECT_KINDS)

    @app.post("/tasks")
    async def task_create(request: Request):
        f = await form(request)
        prio = int(f.get("priority") or 0)
        deps = [int(x) for x in f.get("depends_on", "").replace(",", " ").split() if x.isdigit()]
        with _conn() as conn:
            if f.get("kind") == "goal":
                tid = taskq.add_goal(conn, f["title"], body=f.get("body") or None, customer=f.get("customer") or None,
                                     project=f.get("project") or None, template=f.get("template") or None,
                                     priority=prio or 5, source="dashboard")
            else:
                tid = taskq.add(conn, f["title"], f.get("body", ""), agent=f.get("agent") or None, priority=prio,
                                depends_on=deps, source="dashboard")
            state.event(conn, f"new {f.get('kind') or 'task'} #{tid}: {f['title'][:80]}", kind="task", task_id=tid)
            collab.wake(conn)
        return RedirectResponse(f"/tasks/{tid}" if f.get("open") else "/tasks", status_code=303)

    @app.get("/tasks/{tid}", response_class=HTMLResponse)
    def task_page(request: Request, tid: int):
        with _conn() as conn:
            t = db.get_task(conn, tid)
            if not t:
                raise KeyError(f"task #{tid}")
            m = taskq.meta(t)
            build = None
            if m.get("build"):
                build = state.get_build(conn, m["build"])
            else:
                hit = state.list_builds(conn, limit=1, task_id=tid)
                build = hit[0] if hit else None
            runs = db.list_runs(conn, task_id=tid, limit=20)
            latest = max(runs, key=lambda r: r["id"]) if runs else None
            return page(request, "task.html", t=t, meta=m, deps=taskq.deps(conn, tid),
                        steps=taskq.children(conn, tid), runs=runs,
                        now=live_view(conn, latest["id"]) if latest else None,
                        build=build, events=state.events(conn, task_id=tid, limit=100),
                        parent=db.get_task(conn, t["parent_id"]) if t.get("parent_id") else None)

    @app.post("/tasks/{tid}/{action}")
    def task_action(request: Request, tid: int, action: str):
        with _conn() as conn:
            if action == "cancel":
                taskq.cancel(conn, tid)
            elif action == "retry":
                taskq.requeue(conn, tid, reason="retried from the dashboard")
            elif action == "bump":
                t = db.get_task(conn, tid)
                db.update_task(conn, tid, priority=(t["priority"] or 0) + 5)
            else:
                raise HTTPException(404)
        return back(request, f"/tasks/{tid}")

    # --- customers / projects ------------------------------------------------------------------

    @app.get("/customers", response_class=HTMLResponse)
    def customers_page(request: Request, q: str = ""):
        with _conn() as conn:
            custs = crm.list_customers(conn, search=q or None)
            reqs = crm.list_requests(conn)
            open_by = {}
            for r in reqs:
                if r["status"] != "delivered":
                    open_by[r["customer_slug"]] = open_by.get(r["customer_slug"], 0) + 1
            return page(request, "customers.html", customers=custs, open_by=open_by, q=q,
                        statuses=crm.CUSTOMER_STATUSES)

    @app.post("/customers")
    async def customer_create(request: Request):
        f = await form(request)
        with _conn() as conn:
            c = crm.add_customer(conn, f["name"], company=f.get("company", ""), email=f.get("email", ""),
                                 phone=f.get("phone", ""), status=f.get("status") or "lead",
                                 hourly_rate_cents=crm.parse_money(f["rate"]) if f.get("rate") else 0,
                                 author="dashboard")
        return RedirectResponse(f"/customers/{c['slug']}", status_code=303)

    @app.get("/customers/{slug}", response_class=HTMLResponse)
    def customer_page(request: Request, slug: str):
        with _conn() as conn:
            c = crm.customer_summary(conn, slug)
            builds = {b["project"]: b for b in reversed(state.list_builds(conn, limit=200, customer=c["slug"]))}
            team = roster(conn)
            mine = [a for a in team if c["slug"] in a["customers"]]
            return page(request, "customer.html", c=c, builds=builds, time=crm.list_time(conn, customer=slug),
                        mine=mine, others=[a for a in team if a not in mine],
                        invoices=crm.list_invoices(conn, customer=slug),
                        activity=crm.list_activity(conn, slug, limit=40), kinds=crm.PROJECT_KINDS,
                        statuses=crm.CUSTOMER_STATUSES, req_statuses=crm.REQUEST_STATUSES,
                        inv_statuses=crm.INVOICE_STATUSES, agents=roster(conn))

    @app.post("/customers/{slug}")
    async def customer_edit(request: Request, slug: str):
        f = await form(request)
        fields = {k: f[k] for k in ("name", "company", "email", "phone", "status", "notes") if k in f}
        if f.get("rate"):
            fields["hourly_rate_cents"] = crm.parse_money(f["rate"])
        with _conn() as conn:
            crm.update_customer(conn, slug, author="dashboard", **fields)
        return RedirectResponse(f"/customers/{slug}", status_code=303)

    @app.post("/customers/{slug}/{what}")
    async def customer_add(request: Request, slug: str, what: str):
        f = await form(request)
        with _conn() as conn:
            if what == "projects":
                crm.add_project(conn, slug, f["name"], f.get("kind") or "other", description=f.get("description", ""),
                                author="dashboard")
            elif what == "requests":
                r = crm.add_request(conn, slug, f["title"], body=f.get("body", ""), project=f.get("project") or None,
                                    author="dashboard")
                state.event(conn, f"request {r['uid']} from {slug}: {r['title'][:80]}", kind="crm")
            elif what == "time":
                crm.log_time(conn, f["project"], crm.parse_minutes(f["minutes"]), actor=f.get("actor") or "human",
                             description=f.get("description", ""))
            elif what == "invoices":
                crm.create_invoice(conn, slug, project=f.get("project") or None, author="dashboard")
            elif what == "notes":
                crm.add_note(conn, slug, f["body"], author="dashboard")
            elif what == "contacts":
                crm.add_contact(conn, slug, f["name"], email=f.get("email", ""), phone=f.get("phone", ""),
                                role=f.get("role", ""))
            elif what == "agents":
                customer_agent(conn, crm.get_customer(conn, slug), f)
            else:
                raise HTTPException(404)
        return RedirectResponse(f"/customers/{slug}", status_code=303)

    @app.post("/requests/{ref}/status")
    async def request_status(request: Request, ref: str):
        f = await form(request)
        with _conn() as conn:
            crm.set_request_status(conn, ref, f["status"], author="dashboard")
        return back(request)

    @app.post("/requests/{ref}/build")
    def request_build(request: Request, ref: str):
        """Hand a request to the factory now (the daemon's intake does this for new requests anyway)."""
        with _conn() as conn:
            r = crm.get_request(conn, ref)
            if r.get("task_id"):
                return RedirectResponse(f"/tasks/{r['task_id']}", status_code=303)
            body = f"Customer request {r['uid']} from {r['customer_slug']}.\n\n{r.get('body') or ''}".strip()
            tid = taskq.add_goal(conn, r["title"], body=body, customer=r["customer_slug"],
                                 project=r.get("project_slug"), request=r["uid"], priority=10, source="crm")
            crm.link_task(conn, r["uid"], tid, author="dashboard")
        return RedirectResponse(f"/tasks/{tid}", status_code=303)

    @app.post("/invoices/{ref}/status")
    async def invoice_status(request: Request, ref: str):
        f = await form(request)
        with _conn() as conn:
            crm.set_invoice_status(conn, ref, f["status"], author="dashboard")
        return back(request)

    @app.get("/invoices/{ref}", response_class=HTMLResponse)
    def invoice_page(request: Request, ref: str):
        with _conn() as conn:
            return page(request, "invoice.html", inv=crm.get_invoice(conn, ref), text=crm.render_invoice(conn, ref))

    @app.get("/projects", response_class=HTMLResponse)
    def projects_page(request: Request):
        with _conn() as conn:
            builds = {}
            for b in reversed(state.list_builds(conn, limit=500)):
                builds[(b.get("customer"), b.get("project"))] = b
            return page(request, "projects.html", projects=crm.list_projects(conn), builds=builds)

    # --- pipeline + builds ---------------------------------------------------------------------

    @app.get("/pipeline", response_class=HTMLResponse)
    def pipeline_page(request: Request):
        return page(request, "pipeline.html", cfg=pipeline.load(), agents=agents.list_agents(),
                    engines=[e["name"] for e in engine_status()], sources=pipeline.research.SOURCES,
                    path=str(pipeline.path()))

    @app.post("/pipeline")
    async def pipeline_save(request: Request):
        err = pipeline.save_pipeline(await request.json())
        return JSONResponse({"ok": not err, "error": err}, status_code=400 if err else 200)

    @app.get("/builds", response_class=HTMLResponse)
    def builds_page(request: Request):
        cfg = pipeline.load()
        with _conn() as conn:
            return page(request, "builds.html", builds=state.list_builds(conn, limit=40),
                        lanes=[r["role"] for r in cfg["roles"]][:4] + ["gates"] + [r["role"] for r in cfg["roles"]][4:])

    @app.get("/builds/{bid}", response_class=HTMLResponse)
    def build_page(request: Request, bid: int):
        with _conn() as conn:
            b = state.get_build(conn, bid)
            if not b:
                raise KeyError(f"build #{bid}")
            return page(request, "build.html", b=b, hw=flash.view(b),
                        events=state.events(conn, task_id=b.get("task_id"), limit=200))

    def board_panel(request, bid, error=""):
        with _conn() as conn:
            b = state.get_build(conn, bid)
        if not b:
            raise KeyError(f"build #{bid}")
        return templates_env.TemplateResponse(request, "_flash.html", {"b": b, "hw": flash.view(b), "error": error})

    @app.get("/builds/{bid}/board", response_class=HTMLResponse)
    def build_board(request: Request, bid: int):
        return board_panel(request, bid)

    @app.post("/builds/{bid}/board/{action}", response_class=HTMLResponse)
    async def build_board_action(request: Request, bid: int, action: str):
        """flash: upload the firmware, then show the board's serial output. monitor: serial output only. stop."""
        port = str((await request.form()).get("port") or "")
        with _conn() as conn:
            b = state.get_build(conn, bid)
        if not b:
            raise KeyError(f"build #{bid}")
        error = ""
        try:
            flash.stop(bid) if action == "stop" else flash.start(b, action, port)
        except flash.FlashError as ex:
            error = str(ex)
        return board_panel(request, bid, error)

    @app.post("/builds/{bid}/{action}")
    def build_action(request: Request, bid: int, action: str):
        """ship: open the pull request for a finished build. retry: put a failed build back on the line."""
        with _conn() as conn:
            if not state.get_build(conn, bid):
                raise KeyError(f"build #{bid}")
            try:
                if action == "ship":
                    pipeline.reship(conn, bid)
                elif action == "retry":
                    pipeline.retry(conn, bid)
                    collab.wake(conn)
                else:
                    raise HTTPException(404)
            except pipeline.PipelineError as ex:
                raise ValueError(str(ex))
        return RedirectResponse(f"/builds/{bid}", status_code=303)

    # --- log stream ----------------------------------------------------------------------------

    @app.get("/logs", response_class=HTMLResponse)
    def logs_page(request: Request):
        with _conn() as conn:
            return page(request, "logs.html", events=state.events(conn, limit=200))

    @app.get("/events")
    async def events_stream(request: Request, after: int = 0, once: int = 0):
        async def gen():
            last = after
            while True:
                with _conn() as conn:
                    rows = state.events(conn, after=last, limit=200)
                for e in rows:
                    last = e["id"]
                    yield f"id: {e['id']}\nevent: log\ndata: {json.dumps(e, default=str)}\n\n"
                if once or await request.is_disconnected():
                    break
                yield ": ping\n\n"
                await asyncio.sleep(1.5)
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/runs/{rid}", response_class=HTMLResponse)
    def run_page(request: Request, rid: int):
        with _conn() as conn:
            r = db.get_run(conn, rid)
            if not r:
                raise KeyError(f"run #{rid}")
            return page(request, "run.html", r=r, now=live_view(conn, rid, 2000))

    @app.get("/runs/{rid}/live", response_class=HTMLResponse)
    def run_live(request: Request, rid: int, lines: int = 300):
        with _conn() as conn:
            v = live_view(conn, rid, min(lines, 2000))
            if not v["r"]:
                raise KeyError(f"run #{rid}")
            return templates_env.TemplateResponse(request, "_live.html", v)

    # --- scanner / ideas / usage ---------------------------------------------------------------

    @app.get("/trending", response_class=HTMLResponse)
    def trending_page(request: Request, q: str = "", period: str = ""):
        reg = scanner.load()
        repos = [dict(e, name=k) for k, e in reg.items() if isinstance(e, dict) and "/" in k]
        repos.sort(key=lambda r: -(r.get("stars_per_day") or 0))
        if q:
            ql = q.lower()
            repos = [r for r in repos if ql in json.dumps(r).lower()]
        if period:
            repos = [r for r in repos if period in (r.get("periods") or [])]
        return page(request, "trending.html", repos=repos[:300], total=len(reg), q=q, period=period)

    @app.post("/trending/{owner}/{name}/idea")
    def trending_idea(request: Request, owner: str, name: str):
        with _conn() as conn:
            state.add_idea(conn, f"Build on {owner}/{name}", source="trending", repo=f"{owner}/{name}")
        return back(request, "/ideas")

    @app.get("/ideas", response_class=HTMLResponse)
    def ideas_page(request: Request):
        from .. import daemon
        with _conn() as conn:
            ideas = state.list_ideas(conn)
            for i in ideas:
                atlas = daemon._meta(i).get("atlas")
                atlas = atlas if isinstance(atlas, dict) else {}
                target = daemon.idea_target(i)
                i.update(held=bool(atlas.get("hold")), why=atlas.get("why") or "", rank=daemon.idea_rank(i),
                         target="/".join(target) if target[1] else "")
            # the order Atlas builds in: ranked first, then the oldest; everything already handled goes below
            ideas.sort(key=lambda i: (i["status"] != "new", i["held"], i["rank"] is None, i["rank"] or 0,
                                      i["id"] if i["status"] == "new" else -i["id"]))
            return page(request, "ideas.html", ideas=ideas, auto=bool(state.get(conn, "auto_ideas")),
                        projects=pipeline.known_projects())

    @app.post("/ideas")
    async def idea_create(request: Request):
        f = await form(request)
        with _conn() as conn:
            state.add_idea(conn, f["text"], source="manual", **({"project": f["project"]} if f.get("project") else {}))
        return RedirectResponse("/ideas", status_code=303)

    @app.post("/ideas/auto")
    async def ideas_auto(request: Request):
        f = await form(request)
        with _conn() as conn:
            on = f.get("on") == "1"
            state.put(conn, "auto_ideas", on)
            state.event(conn, f"Auto-build ideas turned {'on' if on else 'off'}", kind="intake", agent="atlas")
        return RedirectResponse("/ideas", status_code=303)

    @app.post("/ideas/{iid}/{action}")
    def idea_action(request: Request, iid: int, action: str):
        from .. import daemon
        with _conn() as conn:
            if action in ("build", "hold", "release"):
                idea = next((i for i in state.list_ideas(conn) if i["id"] == iid), None)
                if not idea:
                    raise KeyError(f"idea #{iid}")
                if action != "build":
                    daemon.set_hold(conn, idea, action == "hold", "held from the dashboard" if action == "hold" else "")
                    return back(request, "/ideas")
                tid = daemon.idea_to_goal(conn, idea)
                return RedirectResponse(f"/tasks/{tid}", status_code=303)
            if action not in ("dismiss", "new"):
                raise HTTPException(404)
            state.update_idea(conn, iid, status="dismissed" if action == "dismiss" else "new")
        return back(request, "/ideas")

    @app.get("/usage", response_class=HTMLResponse)
    def usage_page(request: Request, days: int = 30):
        with _conn() as conn:
            return page(request, "usage.html", use=usage.summary(conn, days=days), days=days,
                        agents=roster(conn), engines=engine_status())

    @app.post("/usage/clear")
    async def usage_clear(request: Request):
        f = await form(request)
        with _conn() as conn:
            usage.clear(conn, f.get("engine") or None)
        return back(request, "/usage")

    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    return app


app = create_app()


def serve(host="127.0.0.1", port=8765, reload=False):
    import uvicorn
    uvicorn.run("factory.web.app:app" if reload else app, host=host, port=port, reload=reload, log_level="info")
