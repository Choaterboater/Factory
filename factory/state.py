"""Layer C runtime state in factory.db: task dependencies, a key/value store (pause flag, cron marks,
rate-limit backoffs), the live event log, ideas, builds (assembly-line jobs), per-run outcomes for
scorecards and the lesson ledger used for skill promotion.

Everything is plain sqlite3 on top of db.connect(); migration 200 is registered at import time."""
import datetime as dt
import json
import logging

from . import config, db

db.register_migration(200, "autonomy: deps, kv, events, ideas, builds, outcomes, lessons", """
CREATE TABLE task_deps (
    task_id    INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    depends_on INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, depends_on)
);
CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    level    TEXT NOT NULL DEFAULT 'info',
    kind     TEXT NOT NULL DEFAULT 'log',
    agent    TEXT,
    task_id  INTEGER,
    message  TEXT NOT NULL
);
CREATE INDEX events_task ON events(task_id);
CREATE TABLE ideas (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    text       TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'manual',   -- manual|scout|trending|research
    status     TEXT NOT NULL DEFAULT 'new',      -- new|queued|built|unshipped|dismissed
    task_id    INTEGER,
    meta       TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE builds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    key         TEXT NOT NULL,
    goal        TEXT NOT NULL DEFAULT '',
    task_id     INTEGER,
    customer    TEXT,
    project     TEXT,
    kind        TEXT,
    status      TEXT NOT NULL DEFAULT 'running',  -- running|pass|pass-with-notes|unshipped|fail|error
    rounds      INTEGER NOT NULL DEFAULT 0,
    dir         TEXT,
    branch      TEXT,
    pr_url      TEXT,
    merged      INTEGER NOT NULL DEFAULT 0,
    attempts    TEXT NOT NULL DEFAULT '[]',       -- JSON: [{role, agent, engine, started, seconds, verdict, exit}]
    error       TEXT NOT NULL DEFAULT '',
    started_at  TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE outcomes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    agent         TEXT NOT NULL,
    task_id       INTEGER,
    run_id        INTEGER,
    role          TEXT,
    ok            INTEGER NOT NULL,
    gates_ok      INTEGER,          -- NULL when no gate ran
    fix_rounds    INTEGER NOT NULL DEFAULT 0,
    duration_secs REAL NOT NULL DEFAULT 0,
    cost_usd      REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE INDEX outcomes_agent ON outcomes(agent, id DESC);
CREATE TABLE lessons (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    agent      TEXT NOT NULL,
    text       TEXT NOT NULL,
    key        TEXT NOT NULL,      -- normalized content words, groups repeats
    ok         INTEGER NOT NULL DEFAULT 1,
    promoted   TEXT,               -- skill name once promoted
    created_at TEXT NOT NULL
);
CREATE INDEX lessons_key ON lessons(key);
""")

db.register_migration(210, "collab: agent chat and inter-agent messages", """
CREATE TABLE messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sender     TEXT NOT NULL,      -- agent slug, or 'you' for the operator
    recipient  TEXT NOT NULL,      -- agent slug, or 'you'
    body       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'chat',  -- chat|message|delegate|result
    task_id    INTEGER,
    run_id     INTEGER,
    created_at TEXT NOT NULL,
    read_at    TEXT
);
CREATE INDEX messages_recipient ON messages(recipient, read_at);
CREATE INDEX messages_sender ON messages(sender, id);
""")

log = logging.getLogger("factory")

# builds.status values. SHIPPED: built and handed to GitHub (with notes: review items still open).
# FINISHED adds "unshipped": built, but the push or the pull request failed. pipeline.py reuses both.
SHIPPED = ("pass", "pass-with-notes")
FINISHED = SHIPPED + ("unshipped",)


def now() -> str:
    return db.now()


def open_db(path=None):
    """factory.db with the core, layer C and CRM tables; safe to share across threads."""
    from . import crm
    conn = db.connect(path)
    crm.migrate(conn)
    return conn


def parse_ts(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


# --- key/value --------------------------------------------------------------------------------

def get(conn, key, default=None):
    r = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def put(conn, key, value):
    with conn:
        conn.execute("INSERT INTO kv (key, value, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                     "value = excluded.value, updated_at = excluded.updated_at", (key, json.dumps(value), now()))


def delete(conn, key):
    with conn:
        conn.execute("DELETE FROM kv WHERE key = ?", (key,))


def items(conn, prefix):
    return {r[0]: json.loads(r[1]) for r in conn.execute("SELECT key, value FROM kv WHERE key LIKE ?", (prefix + "%",))}


def paused(conn) -> bool:
    return bool(get(conn, "paused", False))


def set_paused(conn, value: bool, who="human"):
    put(conn, "paused", bool(value))
    event(conn, f"{'Paused' if value else 'Resumed'} all agents ({who})", kind="pause")


# --- events / live log ------------------------------------------------------------------------

def event(conn, message, *, kind="log", agent=None, task_id=None, level="info") -> int:
    """Append to the live log (dashboard SSE stream) and logs/factory.log."""
    message = str(message)
    with conn:
        cur = conn.execute("INSERT INTO events (ts, level, kind, agent, task_id, message) VALUES (?,?,?,?,?,?)",
                           (now(), level, kind, agent, task_id, message[:4000]))
    getattr(log, level if level in ("info", "warning", "error") else "info")(
        "%s%s%s", f"[{agent}] " if agent else "", f"#{task_id} " if task_id else "", message[:500])
    return cur.lastrowid


def events(conn, after=0, limit=200, task_id=None) -> list[dict]:
    if task_id:
        rows = conn.execute("SELECT * FROM events WHERE id > ? AND task_id = ? ORDER BY id DESC LIMIT ?",
                            (after, task_id, limit))
    else:
        rows = conn.execute("SELECT * FROM events WHERE id > ? ORDER BY id DESC LIMIT ?", (after, limit))
    return [dict(r) for r in rows][::-1]


def setup_logging(name="factory", level=logging.INFO):
    """Log to stderr and $FACTORY_HOME/logs/<name>.log."""
    logs = config.home() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("factory")
    if any(getattr(h, "_factory", False) for h in root.handlers):
        return logs / f"{name}.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for h in (logging.FileHandler(logs / f"{name}.log", encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        h._factory = True
        root.addHandler(h)
    root.setLevel(level)
    return logs / f"{name}.log"


# --- ideas ------------------------------------------------------------------------------------

def add_idea(conn, text, source="manual", **meta) -> int | None:
    """New idea unless the same text is already on file. Returns its id (None for a duplicate)."""
    text = " ".join(str(text).split())
    if not text or conn.execute("SELECT 1 FROM ideas WHERE lower(text) = lower(?)", (text,)).fetchone():
        return None
    with conn:
        cur = conn.execute("INSERT INTO ideas (text, source, meta, created_at, updated_at) VALUES (?,?,?,?,?)",
                           (text, source, json.dumps(meta), now(), now()))
    return cur.lastrowid


def list_ideas(conn, status=None) -> list[dict]:
    sql, args = "SELECT * FROM ideas", []
    if status:
        sql += " WHERE status = ?"; args.append(status)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id DESC", args)]


def update_idea(conn, idea_id, **fields):
    db._update(conn, "ideas", "id", idea_id, fields)


def idea_delivery(conn, task_id) -> tuple[str | None, int | None]:
    """(status, build_id) an idea for this task should have, from its builds:
    ("built", id) when a build has a PR or is merged (the highest such build); ("unshipped", id) when the
    latest build finished without one; (None, id) when the latest build is running or failed; (None, None)
    when the task has no builds (legacy rows: leave the idea as it is)."""
    if task_id is None:
        return None, None
    rows = conn.execute("SELECT id, status, pr_url, merged FROM builds WHERE task_id = ? ORDER BY id DESC",
                        (task_id,)).fetchall()
    if not rows:
        return None, None
    delivered = next((r for r in rows if (r["pr_url"] or "").strip() or r["merged"]), None)
    if delivered:
        return "built", delivered["id"]
    latest = rows[0]
    return ("unshipped" if latest["status"] in FINISHED else None), latest["id"]


def reconcile_ideas(conn) -> list[tuple[int, str, str]]:
    """Set every built/unshipped idea to what idea_delivery() says. Idempotent; returns (id, old, new) changes.
    Ideas that are new, queued or dismissed are never touched."""
    changes = []
    for i in conn.execute("SELECT id, status, task_id FROM ideas WHERE status IN ('built', 'unshipped') "
                          "ORDER BY id").fetchall():
        new, _ = idea_delivery(conn, i["task_id"])
        if new and new != i["status"]:
            update_idea(conn, i["id"], status=new)
            changes.append((i["id"], i["status"], new))
    return changes


# --- builds -----------------------------------------------------------------------------------

def start_build(conn, key, goal, **fields) -> int:
    cols = {"key": key, "goal": goal, **fields, "started_at": now()}
    with conn:
        cur = conn.execute(f"INSERT INTO builds ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                           list(cols.values()))
    return cur.lastrowid


def update_build(conn, build_id, **fields):
    db._update(conn, "builds", "id", build_id, fields)


def get_build(conn, build_id) -> dict | None:
    r = conn.execute("SELECT * FROM builds WHERE id = ?", (build_id,)).fetchone()
    return _build(r)


def list_builds(conn, limit=50, **where) -> list[dict]:
    sql, args = "SELECT * FROM builds", []
    if where:
        sql += " WHERE " + " AND ".join(f"{k} = ?" for k in where); args += list(where.values())
    return [_build(r) for r in conn.execute(sql + " ORDER BY id DESC LIMIT ?", [*args, limit])]


def _build(r):
    if r is None:
        return None
    b = dict(r)
    b["attempts"] = json.loads(b["attempts"] or "[]")
    return b
