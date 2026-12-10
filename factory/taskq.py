"""The task queue: tasks rows with priority, assignee and dependencies (task_deps).

A task is *ready* when it is queued, every task it depends on is done, and its retry time (meta.retry_at,
set after a rate limit) has passed. claim() moves exactly one ready task to running, so two workers never
take the same one. Goals are tasks with meta.kind == "goal"; the assembly line hangs its step tasks
under them (parent_id)."""
import datetime as dt
import json

from . import db, state

OPEN = ("todo", "queued", "running", "blocked", "review")
BOARD = [("queued", "Queued"), ("running", "Running"), ("review", "Review / blocked"), ("done", "Done"),
         ("failed", "Failed")]


def add(conn, title, body="", *, agent=None, priority=0, depends_on=(), parent_id=None, project=None,
        source="manual", status="queued", kind="task", **meta) -> int:
    meta = {"kind": kind, **meta}
    if agent and not db.get_agent(conn, agent):  # tasks.agent references agents: load the roster first
        from . import agents as agents_mod
        agents_mod.sync_db(conn)
        if not db.get_agent(conn, agent):
            raise ValueError(f"no agent named {agent!r}")
    tid = db.create_task(conn, title.strip()[:200] or "task", body, agent=agent, priority=int(priority),
                         parent_id=parent_id, project=project, source=source, status=status, meta=meta)
    for dep in depends_on or ():
        add_dep(conn, tid, int(dep))
    state.event(conn, f"Task #{tid} {kind} queued: {title[:120]}", kind="task", agent=agent, task_id=tid)
    return tid


def add_goal(conn, goal, *, body=None, customer=None, project=None, template=None, request=None, priority=5,
             source="manual", agent="atlas", **meta) -> int:
    """A goal is a whole job for the assembly line (customer request, idea or your own goal)."""
    extra = {k: v for k, v in {"customer": customer, "project_name": project, "template": template,
                               "request": request}.items() if v}
    title = goal.strip().splitlines()[0][:200] if goal.strip() else "goal"
    body = f"{goal.strip()}\n\n{body.strip()}" if body and body.strip() and body.strip() != goal.strip() else goal
    return add(conn, title, body, agent=agent,
               priority=priority, source=source, kind="goal", project=None, **extra, **meta)


def add_dep(conn, task_id, depends_on):
    if task_id == depends_on:
        raise ValueError("a task cannot depend on itself")
    with conn:
        conn.execute("INSERT OR IGNORE INTO task_deps (task_id, depends_on) VALUES (?, ?)", (task_id, depends_on))


def deps(conn, task_id) -> list[int]:
    return [r[0] for r in conn.execute("SELECT depends_on FROM task_deps WHERE task_id = ? ORDER BY depends_on", (task_id,))]


def meta(task: dict) -> dict:
    m = task.get("meta")
    return json.loads(m) if isinstance(m, str) else dict(m or {})


def set_meta(conn, task_id, **fields):
    t = db.get_task(conn, task_id)
    db.update_task(conn, task_id, meta={**meta(t), **fields})


def ready(conn, agent=None, now=None, limit=50) -> list[dict]:
    """Queued tasks whose dependencies are all done, best first (priority, then age)."""
    sql = ("SELECT t.* FROM tasks t WHERE t.status = 'queued' AND NOT EXISTS ("
           "SELECT 1 FROM task_deps d JOIN tasks p ON p.id = d.depends_on WHERE d.task_id = t.id AND p.status != 'done')")
    args = []
    if agent:
        sql += " AND t.agent = ?"; args.append(agent)
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY t.priority DESC, t.id LIMIT ?", [*args, limit * 4])]
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    for r in rows:
        retry = state.parse_ts(meta(r).get("retry_at"))
        if retry is None or retry <= now:
            out.append(r)
    return out[:limit]


def claim(conn, task_id) -> bool:
    with conn:
        cur = conn.execute("UPDATE tasks SET status = 'running', updated_at = ? WHERE id = ? AND status = 'queued'",
                           (db.now(), task_id))
    return cur.rowcount == 1


def requeue(conn, task_id, retry_at=None, reason=""):
    t = db.get_task(conn, task_id)
    m = meta(t)
    if retry_at:
        m["retry_at"] = retry_at
    m["requeues"] = m.get("requeues", 0) + 1
    db.update_task(conn, task_id, status="queued", meta=m)
    state.event(conn, f"Task #{task_id} requeued{': ' + reason if reason else ''}", kind="task", task_id=task_id)


def cancel(conn, task_id):
    db.update_task(conn, task_id, status="cancelled")
    for child in conn.execute("SELECT id FROM tasks WHERE parent_id = ? AND status IN ('todo','queued','blocked')",
                              (task_id,)).fetchall():
        db.update_task(conn, child[0], status="cancelled")
    state.event(conn, f"Task #{task_id} cancelled", kind="task", task_id=task_id)


def children(conn, task_id) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE parent_id = ? ORDER BY id", (task_id,))]


def board(conn, limit=60) -> dict:
    """Kanban columns -> tasks (top-level tasks and goals; pipeline steps show inside their goal)."""
    cols = {k: [] for k, _ in BOARD}
    status_col = {"todo": "queued", "queued": "queued", "running": "running", "review": "review", "blocked": "review",
                  "done": "done", "failed": "failed", "cancelled": "failed"}
    rows = conn.execute("SELECT * FROM tasks WHERE parent_id IS NULL ORDER BY priority DESC, id DESC LIMIT ?",
                        (limit * 5,)).fetchall()
    for r in rows:
        t = dict(r)
        t["meta_d"] = meta(t)
        t["deps"] = deps(conn, t["id"])
        t["steps"] = children(conn, t["id"]) if t["meta_d"].get("kind") == "goal" else []
        col = cols[status_col.get(t["status"], "queued")]
        if len(col) < limit:
            col.append(t)
    return cols
