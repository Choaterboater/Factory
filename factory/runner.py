"""One agent run, end to end: build the prompt, mark the agent Working, call its engine, record the
run and task outcome, mark it Idle. The daemon (layer C) calls run_agent() for queued tasks.

Without an explicit engine the agent's engine is tried first, then its `fallback` list (or the
harnesses.json order); every attempt is recorded as its own runs row."""
import inspect
from pathlib import Path

from . import agents as agents_mod, collab, config, db, live, taskq
from . import engines as engines_mod
from .engines import Engine, EngineResult, get_engine


def _accepts(eng, arg: str) -> bool:
    """Third-party/test engines may predate the live `log` / `effort` arguments."""
    try:
        params = inspect.signature(eng.run).parameters
    except (TypeError, ValueError):
        return False
    return arg in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def _accepts_log(eng) -> bool:
    return _accepts(eng, "log")


class BudgetExceeded(RuntimeError):
    pass


class RateLimited(RuntimeError):
    """Every candidate engine is backing off a subscription/rate limit; `until` is the earliest reset."""

    def __init__(self, msg, until=None):
        super().__init__(msg)
        self.until = until


def run_agent(conn, agent: "agents_mod.Agent", task: str, *, task_id: int | None = None, context: str = "",
              cwd: str | Path | None = None, engine: Engine | str | None = None, model: str | None = None,
              timeout: float | None = None, project: str | None = None, ignore_budget: bool = False,
              roster: list | None = None, fallback: bool = True, role: str | None = None,
              engine_factory=None, busy_status: str = "working") -> tuple[dict, EngineResult]:
    """Run `task` as `agent`. Returns (runs row of the final attempt, its EngineResult). Creates a task
    row when task_id is None. An explicit `engine` (name or instance) disables fallback."""
    db.upsert_agent(conn, agent.slug, **agent.db_fields())
    if not ignore_budget and db.over_budget(conn, agent.slug):
        db.set_agent_status(conn, agent.slug, "paused", "budget")
        raise BudgetExceeded(f"{agent.name} has spent its monthly budget (${agent.budget_usd_month})")
    make = engine_factory or get_engine
    if isinstance(engine, Engine):
        candidates = [engine]
    elif engine or not fallback:
        candidates = [make(engine or agent.engine)]
    else:
        candidates = []
        for name in engines_mod.chain(agent.engine, agent.fallback):
            if engine_factory is None and not engines_mod.usable(name, role):
                continue
            try:
                candidates.append(make(name))
            except KeyError:
                continue
        candidates = candidates or [make(agent.engine)]  # nothing installed: record the missing-engine run
    from . import usage
    limited = usage.limited_engines(conn)
    if limited and not isinstance(engine, Engine):
        allowed = [c for c in candidates if c.name not in limited]
        if not allowed:
            raise RateLimited(f"all engines for {agent.name} are rate-limited", min(limited.values()))
        candidates = allowed
    cwd = Path(cwd or (config.projects_dir() / project if project else config.home()))
    cwd.mkdir(parents=True, exist_ok=True)
    if task_id is None:
        task_id = db.create_task(conn, task.strip().splitlines()[0][:120] if task.strip() else "task", task,
                                 agent=agent.slug, project=project, cwd=str(cwd))
    roster = roster if roster is not None else agents_mod.list_agents(agent.path.parent)
    row = db.get_task(conn, task_id)
    kind = taskq.meta(row).get("kind") if row else None
    is_chat, is_step = kind == "chat", kind == "step"
    chat_ids = []
    if is_chat:
        task, chat_ids = collab.chat_brief(conn, agent)
    mail = [m for m in collab.inbox(conn, agent.slug) if m["kind"] != "chat"]
    prompt = agents_mod.build_prompt(agent, task, context, roster, project, inbox=mail, chat=is_chat, step=is_step)
    db.update_task(conn, task_id, status="running")
    db.set_agent_status(conn, agent.slug, busy_status, "Chatting with you" if is_chat else task.strip()[:200])
    hits = []
    for i, eng in enumerate(candidates):
        # the agent's model (e.g. "opus") only makes sense for the agent's own engine
        use_model = (model if i == 0 else None) or (agent.model if eng.name == agent.engine else None) or eng.default_model
        run_id = db.start_run(conn, eng.name, agent=agent.slug, model=use_model, prompt=prompt, task_id=task_id, cwd=cwd)
        try:
            kw = {"log": live.path(run_id)} if _accepts_log(eng) else {}
            if agent.effort and _accepts(eng, "effort"):
                kw["effort"] = agent.effort
            result = eng.run(prompt, cwd=cwd, model=use_model, timeout=timeout, **kw)
        except Exception as ex:  # record crashes instead of leaving the run "running"
            result = EngineResult(eng.name, use_model, 1, "", 0.0, error=f"{type(ex).__name__}: {ex}")
        run = db.finish_run(conn, run_id, result)
        if not result.ok and usage.rate_limited(f"{result.error}\n{result.output[-2000:]}"):
            hits.append(usage.back_off(conn, eng.name, f"{result.error}\n{result.output[-2000:]}"))
            result.error = ("rate-limited: " + result.error)[:4000]
        if result.ok or result.timed_out:
            break  # success, or a timeout (another engine would likely time out too)
    if not result.ok and len(hits) == len(candidates):
        db.update_task(conn, task_id, status="queued")
        db.set_agent_status(conn, agent.slug, "waiting", f"rate limit until {min(hits):%H:%M} UTC")
        raise RateLimited(f"{agent.name}: every engine hit its rate limit", min(hits))
    # the agent has now seen its inbox (and answered the chat); act on what it said
    collab.mark_read(conn, [m["id"] for m in mail] + chat_ids)
    if result.ok and not is_step:  # a pipeline step that delegates starts a second builder in the same folder
        collab.dispatch(conn, agent, result.output, task_id=task_id, run_id=run["id"], roster=roster)
    db.update_task(conn, task_id, status="done" if result.ok else "failed")
    collab.finished(conn, task_id, agent, result, run_id=run["id"])
    db.set_agent_status(conn, agent.slug, "idle" if result.ok else "error", "" if result.ok else result.error[:200])
    return run, result
