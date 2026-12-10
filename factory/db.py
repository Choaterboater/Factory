"""SQLite data layer (stdlib sqlite3): factory.db under FACTORY_HOME.

Schema changes are numbered migrations applied in order on connect(); later layers add tables by
calling register_migration(version, name, sql) at import time (CRM uses 100+, scheduling 200+) so
versions never collide. Timestamps are ISO-8601 UTC strings; JSON columns hold text."""
import datetime as dt
import json
import sqlite3
from pathlib import Path

from . import config

# DOT Deck's live states (idle/thinking/working/waiting) plus error, blocked (quota) and paused (budget hard stop)
AGENT_STATUSES = ("idle", "thinking", "working", "waiting", "blocked", "error", "paused")
TASK_STATUSES = ("todo", "queued", "running", "blocked", "review", "done", "failed", "cancelled")
RUN_STATUSES = ("running", "ok", "failed", "timeout", "missing-engine")

MIGRATIONS: dict[int, tuple[str, str]] = {}


def register_migration(version: int, name: str, sql: str):
    if version in MIGRATIONS and MIGRATIONS[version][0] != name:
        raise ValueError(f"migration {version} already registered as {MIGRATIONS[version][0]!r}")
    MIGRATIONS[version] = (name, sql)


register_migration(1, "core: agents, tasks, runs", """
CREATE TABLE agents (
    name             TEXT PRIMARY KEY,             -- slug, matches agents/<name>/
    display_name     TEXT NOT NULL,
    role             TEXT NOT NULL DEFAULT '',
    engine           TEXT NOT NULL DEFAULT 'claude',
    model            TEXT,
    reports_to       TEXT,                         -- org chart edge (slug)
    specialties      TEXT NOT NULL DEFAULT '[]',   -- JSON list
    schedule         TEXT NOT NULL DEFAULT '',     -- cron expression, run by the daemon
    budget_usd_month REAL,                         -- NULL = unlimited
    spent_usd_month  REAL NOT NULL DEFAULT 0,
    budget_month     TEXT,                         -- YYYY-MM that spent_usd_month counts
    status           TEXT NOT NULL DEFAULT 'idle', -- AGENT_STATUSES
    status_detail    TEXT NOT NULL DEFAULT '',
    last_heartbeat   TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE TABLE tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL DEFAULT '',
    agent       TEXT REFERENCES agents(name) ON UPDATE CASCADE ON DELETE SET NULL,
    parent_id   INTEGER REFERENCES tasks(id) ON DELETE SET NULL,  -- goal -> task -> subtask
    status      TEXT NOT NULL DEFAULT 'todo',     -- TASK_STATUSES
    priority    INTEGER NOT NULL DEFAULT 0,       -- higher first
    project     TEXT,                             -- projects/<customer>/<project>
    cwd         TEXT,
    source      TEXT NOT NULL DEFAULT 'manual',   -- manual|cron|agent|crm|github
    meta        TEXT NOT NULL DEFAULT '{}',       -- JSON
    due_at      TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX tasks_status ON tasks(status, priority DESC, id);
CREATE INDEX tasks_agent ON tasks(agent, status);
CREATE TABLE runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id       INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    agent         TEXT REFERENCES agents(name) ON UPDATE CASCADE ON DELETE SET NULL,
    engine        TEXT NOT NULL,
    model         TEXT,
    status        TEXT NOT NULL DEFAULT 'running', -- RUN_STATUSES
    cwd           TEXT,
    prompt        TEXT NOT NULL DEFAULT '',
    output        TEXT NOT NULL DEFAULT '',
    error         TEXT NOT NULL DEFAULT '',
    exit_code     INTEGER,
    duration_secs REAL,
    cost_usd      REAL,
    usage         TEXT NOT NULL DEFAULT '{}',      -- JSON
    started_at    TEXT NOT NULL,
    finished_at   TEXT
);
CREATE INDEX runs_agent ON runs(agent, id DESC);
CREATE INDEX runs_task ON runs(task_id);
""")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open (creating if needed) and migrate the database. Rows behave like dicts (sqlite3.Row)."""
    path = Path(path) if path else config.db_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")  # dashboard reads while the daemon writes
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT)")
    done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    for version in sorted(set(MIGRATIONS) - done):
        name, sql = MIGRATIONS[version]
        with conn:
            conn.executescript(f"BEGIN;\n{sql}\nINSERT INTO schema_migrations VALUES ({version}, {_q(name)}, {_q(now())});\nCOMMIT;")
    return max(MIGRATIONS)


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _row(r):
    return dict(r) if r is not None else None


def _update(conn, table, key, value, fields):
    fields = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in fields.items()}
    if "updated_at" in _columns(conn, table):
        fields["updated_at"] = now()
    sets = ", ".join(f"{k} = ?" for k in fields)
    with conn:
        conn.execute(f"UPDATE {table} SET {sets} WHERE {key} = ?", [*fields.values(), value])


def _columns(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


# --- agents -----------------------------------------------------------------------------------

def upsert_agent(conn, name, display_name=None, **fields) -> dict:
    """Insert or update an agent row from its agent.toml. Runtime columns (status, spend) are kept."""
    fields = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in fields.items()}
    ts = now()
    with conn:
        if conn.execute("SELECT 1 FROM agents WHERE name = ?", (name,)).fetchone():
            if display_name:
                fields["display_name"] = display_name
            if fields:
                conn.execute(f"UPDATE agents SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE name = ?",
                             [*fields.values(), ts, name])
        else:
            cols = {"name": name, "display_name": display_name or name, **fields, "created_at": ts, "updated_at": ts}
            conn.execute(f"INSERT INTO agents ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))
    return get_agent(conn, name)


def get_agent(conn, name) -> dict | None:
    return _row(conn.execute("SELECT * FROM agents WHERE name = ?", (name,)).fetchone())


def list_agents(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM agents ORDER BY name")]


def rename_agent(conn, old, new, display_name=None):
    """Rename the slug; tasks/runs follow via ON UPDATE CASCADE, reports_to edges are rewritten."""
    with conn:
        conn.execute("UPDATE agents SET name = ?, display_name = COALESCE(?, display_name), updated_at = ? WHERE name = ?",
                     (new, display_name, now(), old))
        conn.execute("UPDATE agents SET reports_to = ? WHERE reports_to = ?", (new, old))


def set_agent_status(conn, name, status, detail=""):
    """Live status (Idle/Thinking/Working/Waiting/...) plus a heartbeat timestamp."""
    if status not in AGENT_STATUSES:
        raise ValueError(f"status must be one of {AGENT_STATUSES}")
    _update(conn, "agents", "name", name, {"status": status, "status_detail": detail, "last_heartbeat": now()})


def heartbeat(conn, name):
    _update(conn, "agents", "name", name, {"last_heartbeat": now()})


def add_spend(conn, name, usd):
    """Accumulate monthly spend; the counter resets when the month changes."""
    month = now()[:7]
    with conn:
        conn.execute("""UPDATE agents SET
                          spent_usd_month = CASE WHEN budget_month = ? THEN spent_usd_month + ? ELSE ? END,
                          budget_month = ?, updated_at = ? WHERE name = ?""", (month, usd, usd, month, now(), name))


def over_budget(conn, name) -> bool:
    a = get_agent(conn, name)
    return bool(a and a["budget_usd_month"] is not None and a["budget_month"] == now()[:7]
                and a["spent_usd_month"] >= a["budget_usd_month"])


# --- tasks ------------------------------------------------------------------------------------

def create_task(conn, title, body="", agent=None, **fields) -> int:
    ts = now()
    cols = {"title": title, "body": body, "agent": agent, **fields, "created_at": ts, "updated_at": ts}
    cols = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in cols.items()}
    with conn:
        cur = conn.execute(f"INSERT INTO tasks ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))
    return cur.lastrowid


def get_task(conn, task_id) -> dict | None:
    return _row(conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())


def update_task(conn, task_id, **fields):
    if "status" in fields and fields["status"] not in TASK_STATUSES:
        raise ValueError(f"status must be one of {TASK_STATUSES}")
    _update(conn, "tasks", "id", task_id, fields)


def list_tasks(conn, status=None, agent=None, limit=200) -> list[dict]:
    where, args = [], []
    if status:
        where.append("status = ?"); args.append(status)
    if agent:
        where.append("agent = ?"); args.append(agent)
    sql = "SELECT * FROM tasks" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY priority DESC, id LIMIT ?"
    return [dict(r) for r in conn.execute(sql, [*args, limit])]


# --- runs -------------------------------------------------------------------------------------

def start_run(conn, engine, agent=None, model=None, prompt="", task_id=None, cwd=None) -> int:
    with conn:
        cur = conn.execute("INSERT INTO runs (task_id, agent, engine, model, prompt, cwd, started_at) VALUES (?,?,?,?,?,?,?)",
                           (task_id, agent, engine, model, prompt, str(cwd) if cwd else None, now()))
    return cur.lastrowid


def finish_run(conn, run_id, result) -> dict:
    """Record an EngineResult (or a dict shaped like EngineResult.to_dict()) and bill the agent."""
    r = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    _update(conn, "runs", "id", run_id, {
        "status": r.get("status") or ("ok" if r.get("exit_code") == 0 else "failed"),
        "model": r.get("model"), "output": r.get("output") or "", "error": r.get("error") or "",
        "exit_code": r.get("exit_code"), "duration_secs": r.get("duration_secs"), "cost_usd": r.get("cost_usd"),
        "usage": r.get("usage") or {}, "finished_at": now()})
    run = get_run(conn, run_id)
    if run["agent"] and run["cost_usd"]:
        add_spend(conn, run["agent"], run["cost_usd"])
    return run


def get_run(conn, run_id) -> dict | None:
    return _row(conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone())


def list_runs(conn, agent=None, task_id=None, limit=50) -> list[dict]:
    where, args = [], []
    if agent:
        where.append("agent = ?"); args.append(agent)
    if task_id:
        where.append("task_id = ?"); args.append(task_id)
    sql = "SELECT * FROM runs" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
    return [dict(r) for r in conn.execute(sql, [*args, limit])]


from . import state as _state  # noqa: E402,F401  registers the layer C runtime tables (migration 200)
