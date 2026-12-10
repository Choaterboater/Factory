"""One agent run, end to end: build the prompt, mark the agent Working, call its engine, record the
run and task outcome, mark it Idle. The daemon (layer C) calls run_agent() for queued tasks.

Without an explicit engine the agent's engine is tried first, then its `fallback` list (or the
harnesses.json order); every attempt is recorded as its own runs row."""
from pathlib import Path

from . import agents as agents_mod, config, db
from . import engines as engines_mod
from .engines import Engine, EngineResult, get_engine


class BudgetExceeded(RuntimeError):
    pass


def run_agent(conn, agent: "agents_mod.Agent", task: str, *, task_id: int | None = None, context: str = "",
              cwd: str | Path | None = None, engine: Engine | str | None = None, model: str | None = None,
              timeout: float | None = None, project: str | None = None, ignore_budget: bool = False,
              roster: list | None = None, fallback: bool = True, role: str | None = None,
              engine_factory=None) -> tuple[dict, EngineResult]:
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
    cwd = Path(cwd or (config.projects_dir() / project if project else config.home()))
    cwd.mkdir(parents=True, exist_ok=True)
    if task_id is None:
        task_id = db.create_task(conn, task.strip().splitlines()[0][:120] if task.strip() else "task", task,
                                 agent=agent.slug, project=project, cwd=str(cwd))
    roster = roster if roster is not None else agents_mod.list_agents(agent.path.parent)
    prompt = agents_mod.build_prompt(agent, task, context, roster, project)
    db.update_task(conn, task_id, status="running")
    db.set_agent_status(conn, agent.slug, "working", task.strip()[:200])
    for i, eng in enumerate(candidates):
        # the agent's model (e.g. "opus") only makes sense for the agent's own engine
        use_model = (model if i == 0 else None) or (agent.model if eng.name == agent.engine else None) or eng.default_model
        run_id = db.start_run(conn, eng.name, agent=agent.slug, model=use_model, prompt=prompt, task_id=task_id, cwd=cwd)
        try:
            result = eng.run(prompt, cwd=cwd, model=use_model, timeout=timeout)
        except Exception as ex:  # record crashes instead of leaving the run "running"
            result = EngineResult(eng.name, use_model, 1, "", 0.0, error=f"{type(ex).__name__}: {ex}")
        run = db.finish_run(conn, run_id, result)
        if result.ok or result.timed_out:
            break  # success, or a timeout (another engine would likely time out too)
    db.update_task(conn, task_id, status="done" if result.ok else "failed")
    db.set_agent_status(conn, agent.slug, "idle" if result.ok else "error", "" if result.ok else result.error[:200])
    return run, result
