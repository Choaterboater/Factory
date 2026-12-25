CREATE TABLE builds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    key         TEXT NOT NULL,
    goal        TEXT NOT NULL DEFAULT '',
    task_id     INTEGER,
    customer    TEXT,
    project     TEXT,
    kind        TEXT,
    status      TEXT NOT NULL DEFAULT 'running',  -- running|pass|fail|error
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
