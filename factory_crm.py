#!/usr/bin/env python3
"""Factory CRM: customers, contacts, projects, requests, time and invoices, synced to GitHub issues.

Stdlib only. SQLite (FACTORY_HOME/factory.db) is the source of truth; every table this module owns is
prefixed `crm_` and created by idempotent migrations. `sync` mirrors each customer and each request to one
GitHub tracking issue via the `gh` CLI and pulls status changes and comments back.

  python factory_crm.py customer add "Acme Corp" --slug acme --email ops@acme.test --tag web --rate 120
  python factory_crm.py project add acme "Marketing site" --kind web-react-vite
  python factory_crm.py request add acme "Add a pricing page" --project marketing-site
  python factory_crm.py time log acme/marketing-site 1h30m --actor Forge --desc "pricing page"
  python factory_crm.py invoice create acme --item "Hosting setup=250"
  python factory_crm.py sync --dry-run
"""
from __future__ import annotations

import argparse, datetime as dt, json, os, re, sqlite3, subprocess, sys, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = "Choaterboater/Factory"
CUSTOMER_STATUSES = ("lead", "active", "paused", "done")
PROJECT_STATUSES = ("planned", "active", "paused", "done")
REQUEST_STATUSES = ("new", "planned", "in_progress", "delivered")
INVOICE_STATUSES = ("draft", "sent", "paid")
ACTOR_KINDS = ("agent", "human")
PROJECT_KINDS = ("web-react-vite", "api-fastapi", "api-node-ts", "mcp-ts", "mcp-python",
                 "scripts-powershell", "cli-python", "desktop-electron", "other")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class CRMError(Exception):
    """Invalid input or state."""


class NotFound(CRMError):
    """A referenced customer/project/request/invoice does not exist."""


class GhError(CRMError):
    """The gh CLI failed."""


MIGRATIONS = [(1, """
CREATE TABLE IF NOT EXISTS crm_customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  company TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'lead' CHECK (status IN ('lead','active','paused','done')),
  tags TEXT NOT NULL DEFAULT '[]',
  notes TEXT NOT NULL DEFAULT '',
  hourly_rate_cents INTEGER NOT NULL DEFAULT 0,
  github_issue INTEGER, gh_state TEXT, gh_status TEXT, gh_updated_at TEXT, gh_synced_at TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  name TEXT NOT NULL, slug TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','active','paused','done')),
  description TEXT NOT NULL DEFAULT '', repo_path TEXT NOT NULL, github_issue INTEGER,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (customer_id, slug));
CREATE TABLE IF NOT EXISTS crm_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  project_id INTEGER REFERENCES crm_projects(id) ON DELETE SET NULL,
  title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','planned','in_progress','delivered')),
  task_id INTEGER,
  github_issue INTEGER, gh_state TEXT, gh_status TEXT, gh_updated_at TEXT, gh_synced_at TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_activity (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  project_id INTEGER REFERENCES crm_projects(id) ON DELETE SET NULL,
  request_id INTEGER REFERENCES crm_requests(id) ON DELETE SET NULL,
  kind TEXT NOT NULL DEFAULT 'note', body TEXT NOT NULL, author TEXT NOT NULL DEFAULT 'human',
  github_comment_id TEXT UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_invoices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  number TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','sent','paid')),
  currency TEXT NOT NULL DEFAULT 'USD',
  subtotal_cents INTEGER NOT NULL DEFAULT 0, tax_percent REAL NOT NULL DEFAULT 0,
  tax_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL DEFAULT 0,
  notes TEXT NOT NULL DEFAULT '', issued_at TEXT NOT NULL, due_at TEXT NOT NULL,
  sent_at TEXT, paid_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_time_entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES crm_customers(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES crm_projects(id) ON DELETE CASCADE,
  request_id INTEGER REFERENCES crm_requests(id) ON DELETE SET NULL,
  minutes INTEGER NOT NULL CHECK (minutes > 0),
  actor TEXT NOT NULL, actor_kind TEXT NOT NULL CHECK (actor_kind IN ('agent','human')),
  description TEXT NOT NULL DEFAULT '', rate_cents INTEGER, work_date TEXT NOT NULL,
  invoice_id INTEGER REFERENCES crm_invoices(id) ON DELETE SET NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crm_invoice_lines (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES crm_invoices(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, description TEXT NOT NULL, quantity REAL NOT NULL DEFAULT 1,
  unit_cents INTEGER NOT NULL, amount_cents INTEGER NOT NULL,
  time_entry_id INTEGER REFERENCES crm_time_entries(id) ON DELETE SET NULL);
CREATE TABLE IF NOT EXISTS crm_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS crm_requests_customer ON crm_requests(customer_id, status);
CREATE INDEX IF NOT EXISTS crm_activity_customer ON crm_activity(customer_id, created_at);
CREATE INDEX IF NOT EXISTS crm_time_project ON crm_time_entries(project_id, invoice_id);
""")]


# ---------------------------------------------------------------- connection / helpers
def default_db_path() -> Path:
    return Path(os.environ.get("FACTORY_HOME") or HERE) / "factory.db"


def connect(db_path=None) -> sqlite3.Connection:
    """Open factory.db (FACTORY_HOME/factory.db by default) and apply pending crm_ migrations."""
    path = Path(db_path) if db_path else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn) -> list:
    """Apply missing migrations; returns the versions applied. Safe to call repeatedly or concurrently."""
    conn.execute("CREATE TABLE IF NOT EXISTS crm_schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
    conn.commit()
    done = {r[0] for r in conn.execute("SELECT version FROM crm_schema_migrations")}
    applied = []
    for version, sql in MIGRATIONS:
        if version in done:
            continue
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{sql}\nINSERT OR IGNORE INTO crm_schema_migrations "
                               f"VALUES ({int(version)}, '{_now()}');\nCOMMIT;")
        except sqlite3.Error:
            conn.rollback()
            raise
        applied.append(version)
    return applied


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _today() -> str:
    return dt.date.today().isoformat()


def slugify(text: str, maxlen: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:maxlen].strip("-")
    if not s:
        raise CRMError(f"cannot derive a slug from {text!r}; pass one explicitly")
    return s if not s.isdigit() else f"n{s}"[:maxlen]


def _check_slug(slug: str) -> str:
    slug = (slug or "").strip().lower()
    if not SLUG_RE.match(slug) or slug.isdigit():
        raise CRMError(f"invalid slug {slug!r}: use 1-40 chars of a-z, 0-9 and '-', not all digits")
    return slug


def _check(value, allowed, what):
    if value not in allowed:
        raise CRMError(f"invalid {what} {value!r}; expected one of: {', '.join(allowed)}")
    return value


def _tags(tags) -> list:
    if isinstance(tags, str):
        tags = tags.split(",")
    out = []
    for t in tags or ():
        t = str(t).strip().lower()
        if t and t not in out:
            out.append(t)
    return out


def _dict(row, table=None):
    if row is None:
        return None
    d = dict(row)
    if "tags" in d and isinstance(d["tags"], str):
        d["tags"] = json.loads(d["tags"] or "[]")
    return d


def _is_id(ref) -> bool:
    return isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit())


def _log(conn, customer_id, kind, body, *, author="factory", project_id=None, request_id=None,
         github_comment_id=None, created_at=None):
    conn.execute("INSERT INTO crm_activity (customer_id, project_id, request_id, kind, body, author, "
                 "github_comment_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                 (customer_id, project_id, request_id, kind, body, author, github_comment_id, created_at or _now()))


def parse_minutes(value) -> int:
    """'90', '90m', '1h', '1h30m', '1.5h' or '1:30' -> minutes."""
    if isinstance(value, (int, float)):
        minutes = round(value)
    else:
        s = str(value).strip().lower().replace(" ", "")
        if re.fullmatch(r"\d+", s):
            minutes = int(s)
        elif m := re.fullmatch(r"(\d+):(\d{1,2})", s):
            minutes = int(m[1]) * 60 + int(m[2])
        elif m := re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+)m(?:in)?)?", s):
            if not (m[1] or m[2]):
                raise CRMError(f"cannot parse duration {value!r}")
            minutes = round(float(m[1] or 0) * 60) + int(m[2] or 0)
        else:
            raise CRMError(f"cannot parse duration {value!r}")
    if minutes <= 0:
        raise CRMError("duration must be positive")
    return minutes


def parse_money(value) -> int:
    """'120', '120.5', '$1,200.00' -> cents."""
    if isinstance(value, int):
        return value * 100
    s = str(value).strip().replace(",", "").lstrip("$")
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", s):
        raise CRMError(f"cannot parse amount {value!r}")
    whole, _, frac = s.lstrip("-").partition(".")
    cents = int(whole) * 100 + int((frac + "00")[:2])
    return -cents if s.startswith("-") else cents


def format_money(cents: int, currency: str = "USD") -> str:
    sign = "-" if cents < 0 else ""
    amount = f"{abs(cents) / 100:,.2f}"
    return f"{sign}${amount}" if currency == "USD" else f"{sign}{amount} {currency}"


# ---------------------------------------------------------------- settings
def get_setting(conn, key, default=None):
    r = conn.execute("SELECT value FROM crm_settings WHERE key = ?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(conn, key, value):
    with conn:
        if value is None:
            conn.execute("DELETE FROM crm_settings WHERE key = ?", (key,))
        else:
            conn.execute("INSERT INTO crm_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (key, str(value)))


# ---------------------------------------------------------------- customers
def _customer_row(conn, ref):
    if isinstance(ref, sqlite3.Row) or isinstance(ref, dict):
        ref = ref["id"]
    if _is_id(ref):
        r = conn.execute("SELECT * FROM crm_customers WHERE id = ?", (int(ref),)).fetchone()
    else:
        r = conn.execute("SELECT * FROM crm_customers WHERE slug = ?", (str(ref).strip().lower(),)).fetchone()
        if r is None:
            rows = conn.execute("SELECT * FROM crm_customers WHERE lower(name) = lower(?)", (str(ref).strip(),)).fetchall()
            if len(rows) > 1:
                raise CRMError(f"customer name {ref!r} is ambiguous; use the slug")
            r = rows[0] if rows else None
    if r is None:
        raise NotFound(f"no customer {ref!r}")
    return r


def add_customer(conn, name, *, slug=None, company="", email="", phone="", status="lead", tags=(), notes="",
                 hourly_rate_cents=0, author="human") -> dict:
    name = (name or "").strip()
    if not name:
        raise CRMError("customer name is required")
    slug = _check_slug(slug or slugify(name))
    _check(status, CUSTOMER_STATUSES, "customer status")
    now = _now()
    with conn:
        try:
            cur = conn.execute(
                "INSERT INTO crm_customers (slug, name, company, email, phone, status, tags, notes, hourly_rate_cents, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (slug, name, company, email, phone, status, json.dumps(_tags(tags)), notes, int(hourly_rate_cents), now, now))
        except sqlite3.IntegrityError:
            raise CRMError(f"customer slug {slug!r} already exists") from None
        _log(conn, cur.lastrowid, "created", f"Customer {name} added as {status}", author=author)
    return get_customer(conn, cur.lastrowid)


def get_customer(conn, ref) -> dict:
    """Customer by id, slug or exact name."""
    return _dict(_customer_row(conn, ref))


def list_customers(conn, *, status=None, tag=None, search=None) -> list:
    sql, args = "SELECT * FROM crm_customers WHERE 1=1", []
    if status:
        sql += " AND status = ?"; args.append(_check(status, CUSTOMER_STATUSES, "customer status"))
    if search:
        sql += " AND (name LIKE ? OR company LIKE ? OR slug LIKE ?)"; args += [f"%{search}%"] * 3
    rows = [_dict(r) for r in conn.execute(sql + " ORDER BY lower(name)", args)]
    return [r for r in rows if tag.lower() in r["tags"]] if tag else rows


def update_customer(conn, ref, *, author="human", **fields) -> dict:
    """Update name/company/email/phone/status/tags/notes/hourly_rate_cents. The slug is immutable."""
    allowed = {"name", "company", "email", "phone", "status", "tags", "notes", "hourly_rate_cents"}
    bad = set(fields) - allowed
    if bad:
        raise CRMError(f"cannot update customer field(s): {', '.join(sorted(bad))}")
    row = _customer_row(conn, ref)
    fields = {k: v for k, v in fields.items() if v is not None}
    if "status" in fields:
        _check(fields["status"], CUSTOMER_STATUSES, "customer status")
    if "tags" in fields:
        fields["tags"] = json.dumps(_tags(fields["tags"]))
    if "name" in fields and not str(fields["name"]).strip():
        raise CRMError("customer name is required")
    if not fields:
        return _dict(row)
    with conn:
        conn.execute(f"UPDATE crm_customers SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?",
                     [*fields.values(), _now(), row["id"]])
        if fields.get("status", row["status"]) != row["status"]:
            _log(conn, row["id"], "status", f"Customer status {row['status']} -> {fields['status']}", author=author)
    return get_customer(conn, row["id"])


def set_customer_status(conn, ref, status, *, author="human") -> dict:
    return update_customer(conn, ref, status=status, author=author)


# ---------------------------------------------------------------- contacts
def add_contact(conn, customer, name, *, email="", phone="", role="", notes="") -> dict:
    c = _customer_row(conn, customer)
    if not (name or "").strip():
        raise CRMError("contact name is required")
    with conn:
        cur = conn.execute("INSERT INTO crm_contacts (customer_id, name, email, phone, role, notes, created_at) "
                           "VALUES (?,?,?,?,?,?,?)", (c["id"], name.strip(), email, phone, role, notes, _now()))
    return _dict(conn.execute("SELECT * FROM crm_contacts WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_contacts(conn, customer) -> list:
    c = _customer_row(conn, customer)
    return [_dict(r) for r in conn.execute("SELECT * FROM crm_contacts WHERE customer_id = ? ORDER BY id", (c["id"],))]


# ---------------------------------------------------------------- projects
def known_kinds() -> list:
    """Built-in project kinds plus any template ids found under templates/ in the repo or FACTORY_HOME."""
    kinds = list(PROJECT_KINDS)
    for base in {HERE, Path(os.environ.get("FACTORY_HOME") or HERE)}:
        tdir = base / "templates"
        if tdir.is_dir():
            kinds += sorted(p.name for p in tdir.iterdir() if p.is_dir() and SLUG_RE.match(p.name) and p.name not in kinds)
    return kinds


def _project_row(conn, ref, customer=None):
    if isinstance(ref, (sqlite3.Row, dict)):
        ref = ref["id"]
    if _is_id(ref):
        r = conn.execute("SELECT * FROM crm_projects WHERE id = ?", (int(ref),)).fetchone()
        if r is None:
            raise NotFound(f"no project {ref!r}")
        return r
    ref = str(ref).strip().lower()
    if "/" in ref:
        customer, ref = ref.split("/", 1)
    if customer is not None:
        c = _customer_row(conn, customer)
        rows = conn.execute("SELECT * FROM crm_projects WHERE customer_id = ? AND slug = ?", (c["id"], ref)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM crm_projects WHERE slug = ?", (ref,)).fetchall()
    if len(rows) > 1:
        raise CRMError(f"project {ref!r} exists for several customers; use <customer>/<project>")
    if not rows:
        raise NotFound(f"no project {ref!r}")
    return rows[0]


def add_project(conn, customer, name, kind, *, slug=None, status="planned", description="", author="human") -> dict:
    c = _customer_row(conn, customer)
    name = (name or "").strip()
    if not name:
        raise CRMError("project name is required")
    _check(kind, known_kinds(), "project kind")
    _check(status, PROJECT_STATUSES, "project status")
    slug = _check_slug(slug or slugify(name))
    now = _now()
    with conn:
        try:
            cur = conn.execute(
                "INSERT INTO crm_projects (customer_id, name, slug, kind, status, description, repo_path, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (c["id"], name, slug, kind, status, description, f"projects/{c['slug']}/{slug}", now, now))
        except sqlite3.IntegrityError:
            raise CRMError(f"project {c['slug']}/{slug} already exists") from None
        _log(conn, c["id"], "project", f"Project {name} ({kind}) added", author=author, project_id=cur.lastrowid)
    return get_project(conn, cur.lastrowid)


def get_project(conn, ref, customer=None) -> dict:
    """Project by id, '<customer>/<project>' or a slug (optionally scoped to `customer`)."""
    r = _dict(_project_row(conn, ref, customer))
    r["customer_slug"] = conn.execute("SELECT slug FROM crm_customers WHERE id = ?", (r["customer_id"],)).fetchone()[0]
    return r


def list_projects(conn, *, customer=None, status=None) -> list:
    sql = "SELECT p.*, c.slug AS customer_slug FROM crm_projects p JOIN crm_customers c ON c.id = p.customer_id WHERE 1=1"
    args = []
    if customer is not None:
        sql += " AND p.customer_id = ?"; args.append(_customer_row(conn, customer)["id"])
    if status:
        sql += " AND p.status = ?"; args.append(_check(status, PROJECT_STATUSES, "project status"))
    return [_dict(r) for r in conn.execute(sql + " ORDER BY c.slug, p.slug", args)]


def update_project(conn, ref, *, customer=None, author="human", **fields) -> dict:
    """Update name/kind/status/description. Slug and repo_path are immutable."""
    allowed = {"name", "kind", "status", "description"}
    bad = set(fields) - allowed
    if bad:
        raise CRMError(f"cannot update project field(s): {', '.join(sorted(bad))}")
    row = _project_row(conn, ref, customer)
    fields = {k: v for k, v in fields.items() if v is not None}
    if "status" in fields:
        _check(fields["status"], PROJECT_STATUSES, "project status")
    if "kind" in fields:
        _check(fields["kind"], known_kinds(), "project kind")
    if not fields:
        return get_project(conn, row["id"])
    with conn:
        conn.execute(f"UPDATE crm_projects SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?",
                     [*fields.values(), _now(), row["id"]])
        if fields.get("status", row["status"]) != row["status"]:
            _log(conn, row["customer_id"], "status", f"Project {row['slug']} status {row['status']} -> {fields['status']}",
                 author=author, project_id=row["id"])
    return get_project(conn, row["id"])


# ---------------------------------------------------------------- requests
def _request_row(conn, ref):
    if isinstance(ref, (sqlite3.Row, dict)):
        ref = ref["id"]
    if _is_id(ref):
        r = conn.execute("SELECT * FROM crm_requests WHERE id = ?", (int(ref),)).fetchone()
    else:
        r = conn.execute("SELECT * FROM crm_requests WHERE uid = ?", (str(ref),)).fetchone()
    if r is None:
        raise NotFound(f"no request {ref!r}")
    return r


def _project_for(conn, customer_row, project):
    if project is None or project == "":
        return None
    p = _project_row(conn, project, None if _is_id(project) or "/" in str(project) else customer_row["id"])
    if p["customer_id"] != customer_row["id"]:
        raise CRMError(f"project {p['slug']!r} belongs to another customer")
    return p


def add_request(conn, customer, title, *, body="", project=None, status="new", author="human") -> dict:
    """Record something the customer asked for. It becomes work once linked to a task (see link_task)."""
    c = _customer_row(conn, customer)
    title = (title or "").strip()
    if not title:
        raise CRMError("request title is required")
    _check(status, REQUEST_STATUSES, "request status")
    p = _project_for(conn, c, project)
    now = _now()
    with conn:
        cur = conn.execute(
            "INSERT INTO crm_requests (uid, customer_id, project_id, title, body, status, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (uuid.uuid4().hex[:12], c["id"], p["id"] if p else None, title, body, status, now, now))
        _log(conn, c["id"], "request", f"Request: {title}", author=author,
             project_id=p["id"] if p else None, request_id=cur.lastrowid)
    return get_request(conn, cur.lastrowid)


def get_request(conn, ref) -> dict:
    """Request by id or uid, with customer_slug and project_slug."""
    r = _dict(_request_row(conn, ref))
    r["customer_slug"] = conn.execute("SELECT slug FROM crm_customers WHERE id = ?", (r["customer_id"],)).fetchone()[0]
    p = conn.execute("SELECT slug FROM crm_projects WHERE id = ?", (r["project_id"],)).fetchone() if r["project_id"] else None
    r["project_slug"] = p[0] if p else None
    return r


def list_requests(conn, *, customer=None, status=None, project=None) -> list:
    sql = ("SELECT r.*, c.slug AS customer_slug, p.slug AS project_slug FROM crm_requests r "
           "JOIN crm_customers c ON c.id = r.customer_id LEFT JOIN crm_projects p ON p.id = r.project_id WHERE 1=1")
    args = []
    if customer is not None:
        sql += " AND r.customer_id = ?"; args.append(_customer_row(conn, customer)["id"])
    if project is not None:
        sql += " AND r.project_id = ?"; args.append(_project_row(conn, project, customer)["id"])
    if status:
        sql += " AND r.status = ?"; args.append(_check(status, REQUEST_STATUSES, "request status"))
    return [_dict(r) for r in conn.execute(sql + " ORDER BY r.id", args)]


def update_request(conn, ref, *, author="human", **fields) -> dict:
    """Update title/body/status/project/task_id. Pass project='' to unlink the project."""
    allowed = {"title", "body", "status", "project", "task_id"}
    bad = set(fields) - allowed
    if bad:
        raise CRMError(f"cannot update request field(s): {', '.join(sorted(bad))}")
    row = _request_row(conn, ref)
    fields = {k: v for k, v in fields.items() if v is not None}
    if "status" in fields:
        _check(fields["status"], REQUEST_STATUSES, "request status")
    if "title" in fields and not str(fields["title"]).strip():
        raise CRMError("request title is required")
    if "project" in fields:
        p = _project_for(conn, _customer_row(conn, row["customer_id"]), fields.pop("project"))
        fields["project_id"] = p["id"] if p else None
    if not fields:
        return get_request(conn, row["id"])
    with conn:
        conn.execute(f"UPDATE crm_requests SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?",
                     [*fields.values(), _now(), row["id"]])
        if fields.get("status", row["status"]) != row["status"]:
            _log(conn, row["customer_id"], "status", f"Request #{row['id']} status {row['status']} -> {fields['status']}",
                 author=author, project_id=fields.get("project_id", row["project_id"]), request_id=row["id"])
        if "task_id" in fields and fields["task_id"] != row["task_id"]:
            _log(conn, row["customer_id"], "task", f"Request #{row['id']} linked to task {fields['task_id']}",
                 author=author, request_id=row["id"])
    return get_request(conn, row["id"])


def set_request_status(conn, ref, status, *, author="human") -> dict:
    return update_request(conn, ref, status=status, author=author)


def link_task(conn, ref, task_id, *, project=None, author="human") -> dict:
    """Attach a factory task to a request; a 'new' request becomes 'planned'."""
    row = _request_row(conn, ref)
    status = "planned" if row["status"] == "new" else None
    return update_request(conn, row["id"], task_id=task_id, project=project, status=status, author=author)


# ---------------------------------------------------------------- notes / activity
def add_note(conn, customer, body, *, author="human", project=None, request=None, kind="note") -> dict:
    c = _customer_row(conn, customer)
    if not (body or "").strip():
        raise CRMError("note text is required")
    p = _project_for(conn, c, project)
    r = _request_row(conn, request) if request is not None else None
    with conn:
        _log(conn, c["id"], kind, body.strip(), author=author, project_id=p["id"] if p else None,
             request_id=r["id"] if r else None)
        rid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    return _dict(conn.execute("SELECT * FROM crm_activity WHERE id = ?", (rid,)).fetchone())


def list_activity(conn, customer=None, *, project=None, request=None, kind=None, limit=50) -> list:
    """Activity log, newest first."""
    sql, args = "SELECT * FROM crm_activity WHERE 1=1", []
    if customer is not None:
        sql += " AND customer_id = ?"; args.append(_customer_row(conn, customer)["id"])
    if project is not None:
        sql += " AND project_id = ?"; args.append(_project_row(conn, project, customer)["id"])
    if request is not None:
        sql += " AND request_id = ?"; args.append(_request_row(conn, request)["id"])
    if kind:
        sql += " AND kind = ?"; args.append(kind)
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    return [_dict(r) for r in conn.execute(sql, [*args, int(limit)])]


# ---------------------------------------------------------------- time
def log_time(conn, project, minutes, *, actor="human", actor_kind=None, description="", request=None,
             work_date=None, rate_cents=None, customer=None) -> dict:
    """Log work on a project. `minutes` accepts ints or strings like '1h30m'. Non-human actors are agents."""
    p = _project_row(conn, project, customer)
    minutes = parse_minutes(minutes)
    actor = (actor or "human").strip()
    if actor_kind is None:
        actor_kind = "human" if actor.lower() in ("human", "me", "user") else "agent"
    _check(actor_kind, ACTOR_KINDS, "actor kind")
    work_date = work_date or _today()
    dt.date.fromisoformat(work_date)
    r = _request_row(conn, request) if request is not None else None
    if r is not None and r["customer_id"] != p["customer_id"]:
        raise CRMError("request belongs to another customer")
    with conn:
        cur = conn.execute(
            "INSERT INTO crm_time_entries (customer_id, project_id, request_id, minutes, actor, actor_kind, description, "
            "rate_cents, work_date, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (p["customer_id"], p["id"], r["id"] if r else None, minutes, actor, actor_kind, description, rate_cents,
             work_date, _now()))
    return _dict(conn.execute("SELECT * FROM crm_time_entries WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_time(conn, *, customer=None, project=None, unbilled=None, since=None, until=None) -> list:
    sql = ("SELECT t.*, p.slug AS project_slug FROM crm_time_entries t JOIN crm_projects p ON p.id = t.project_id WHERE 1=1")
    args = []
    if customer is not None:
        sql += " AND t.customer_id = ?"; args.append(_customer_row(conn, customer)["id"])
    if project is not None:
        sql += " AND t.project_id = ?"; args.append(_project_row(conn, project, customer)["id"])
    if unbilled is True:
        sql += " AND t.invoice_id IS NULL"
    elif unbilled is False:
        sql += " AND t.invoice_id IS NOT NULL"
    if since:
        sql += " AND t.work_date >= ?"; args.append(since)
    if until:
        sql += " AND t.work_date <= ?"; args.append(until)
    return [_dict(r) for r in conn.execute(sql + " ORDER BY t.work_date, t.id", args)]


# ---------------------------------------------------------------- invoices
def _invoice_row(conn, ref):
    if isinstance(ref, (sqlite3.Row, dict)):
        ref = ref["id"]
    if _is_id(ref):
        r = conn.execute("SELECT * FROM crm_invoices WHERE id = ?", (int(ref),)).fetchone()
    else:
        r = conn.execute("SELECT * FROM crm_invoices WHERE number = ?", (str(ref).upper(),)).fetchone()
    if r is None:
        raise NotFound(f"no invoice {ref!r}")
    return r


def _next_invoice_number(conn, year) -> str:
    rows = conn.execute("SELECT number FROM crm_invoices WHERE number LIKE ?", (f"INV-{year}-%",)).fetchall()
    seq = max((int(n[0].rsplit("-", 1)[1]) for n in rows if n[0].rsplit("-", 1)[1].isdigit()), default=0) + 1
    return f"INV-{year}-{seq:04d}"


def _normalize_items(items):
    out = []
    for it in items or ():
        if isinstance(it, dict):
            desc, qty = it.get("description", ""), float(it.get("quantity", 1))
            unit = it["unit_cents"] if "unit_cents" in it else it["amount_cents"]
        else:
            desc, unit = it[0], it[1]
            qty = float(it[2]) if len(it) > 2 else 1.0
        if not str(desc).strip():
            raise CRMError("invoice item needs a description")
        out.append((str(desc).strip(), qty, int(unit), round(qty * int(unit))))
    return out


def create_invoice(conn, customer, *, items=(), include_time=True, project=None, since=None, until=None,
                   rate_cents=None, tax_percent=0.0, currency="USD", notes="", due_days=30, author="human") -> dict:
    """Draft an invoice from the customer's unbilled time entries plus fixed `items`.

    items: (description, unit_cents[, quantity]) tuples or dicts. Time is billed at the entry's own rate, else
    `rate_cents`, else the customer's hourly_rate_cents. Billed entries are linked so they are not billed twice.
    """
    c = _customer_row(conn, customer)
    fixed = _normalize_items(items)
    entries = []
    if include_time:
        p = _project_for(conn, c, project)
        entries = [e for e in list_time(conn, customer=c["id"], unbilled=True, since=since, until=until)
                   if p is None or e["project_id"] == p["id"]]
    if not entries and not fixed:
        raise CRMError(f"nothing to invoice for {c['slug']}: no unbilled time and no items")
    default_rate = c["hourly_rate_cents"] if rate_cents is None else int(rate_cents)
    lines = []
    for e in entries:
        rate = e["rate_cents"] if e["rate_cents"] is not None else default_rate
        desc = f"{e['work_date']} {e['project_slug']}: {e['description'] or 'work'} ({e['actor']})"
        lines.append((desc, round(e["minutes"] / 60, 2), rate, round(e["minutes"] * rate / 60), e["id"]))
    lines += [(*f, None) for f in fixed]
    subtotal = sum(l[3] for l in lines)
    tax = round(subtotal * float(tax_percent) / 100)
    today = dt.date.today()
    now = _now()
    with conn:
        number = _next_invoice_number(conn, today.year)
        cur = conn.execute(
            "INSERT INTO crm_invoices (number, customer_id, status, currency, subtotal_cents, tax_percent, tax_cents, "
            "total_cents, notes, issued_at, due_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (number, c["id"], "draft", currency, subtotal, float(tax_percent), tax, subtotal + tax, notes,
             today.isoformat(), (today + dt.timedelta(days=int(due_days))).isoformat(), now, now))
        inv_id = cur.lastrowid
        for pos, (desc, qty, unit, amount, entry_id) in enumerate(lines, 1):
            conn.execute("INSERT INTO crm_invoice_lines (invoice_id, position, description, quantity, unit_cents, "
                         "amount_cents, time_entry_id) VALUES (?,?,?,?,?,?,?)", (inv_id, pos, desc, qty, unit, amount, entry_id))
            if entry_id:
                conn.execute("UPDATE crm_time_entries SET invoice_id = ? WHERE id = ?", (inv_id, entry_id))
        _log(conn, c["id"], "invoice", f"Invoice {number} drafted: {format_money(subtotal + tax, currency)}", author=author)
    return get_invoice(conn, inv_id)


def get_invoice(conn, ref) -> dict:
    """Invoice by id or number, with `lines` and `customer`."""
    inv = _dict(_invoice_row(conn, ref))
    inv["lines"] = [_dict(r) for r in conn.execute(
        "SELECT * FROM crm_invoice_lines WHERE invoice_id = ? ORDER BY position", (inv["id"],))]
    inv["customer"] = get_customer(conn, inv["customer_id"])
    return inv


def list_invoices(conn, *, customer=None, status=None) -> list:
    sql = "SELECT i.*, c.slug AS customer_slug FROM crm_invoices i JOIN crm_customers c ON c.id = i.customer_id WHERE 1=1"
    args = []
    if customer is not None:
        sql += " AND i.customer_id = ?"; args.append(_customer_row(conn, customer)["id"])
    if status:
        sql += " AND i.status = ?"; args.append(_check(status, INVOICE_STATUSES, "invoice status"))
    return [_dict(r) for r in conn.execute(sql + " ORDER BY i.id", args)]


def set_invoice_status(conn, ref, status, *, author="human") -> dict:
    """draft -> sent -> paid (sent may go back to draft). Records sent_at/paid_at."""
    inv = _invoice_row(conn, ref)
    _check(status, INVOICE_STATUSES, "invoice status")
    if status == inv["status"]:
        return get_invoice(conn, inv["id"])
    if inv["status"] == "paid":
        raise CRMError(f"invoice {inv['number']} is already paid")
    now = _now()
    with conn:
        conn.execute("UPDATE crm_invoices SET status = ?, updated_at = ?, "
                     "sent_at = CASE WHEN ? = 'sent' THEN ? WHEN ? = 'draft' THEN NULL ELSE COALESCE(sent_at, ?) END, "
                     "paid_at = CASE WHEN ? = 'paid' THEN ? ELSE paid_at END WHERE id = ?",
                     (status, now, status, now, status, now, status, now, inv["id"]))
        _log(conn, inv["customer_id"], "invoice", f"Invoice {inv['number']} {inv['status']} -> {status}", author=author)
    return get_invoice(conn, inv["id"])


def delete_invoice(conn, ref) -> None:
    """Delete a draft invoice and release its time entries for re-billing."""
    inv = _invoice_row(conn, ref)
    if inv["status"] != "draft":
        raise CRMError(f"only draft invoices can be deleted ({inv['number']} is {inv['status']})")
    with conn:
        conn.execute("UPDATE crm_time_entries SET invoice_id = NULL WHERE invoice_id = ?", (inv["id"],))
        conn.execute("DELETE FROM crm_invoices WHERE id = ?", (inv["id"],))
        _log(conn, inv["customer_id"], "invoice", f"Draft invoice {inv['number']} deleted")


def render_invoice(conn, ref) -> str:
    """Invoice as Markdown."""
    inv = get_invoice(conn, ref)
    c, cur = inv["customer"], inv["currency"]
    m = lambda cents: format_money(cents, cur)
    bill_to = c["name"] + (f" ({c['company']})" if c["company"] else "")
    out = [f"# Invoice {inv['number']}", "",
           f"**Status:** {inv['status']}  ", f"**Issued:** {inv['issued_at']}  ", f"**Due:** {inv['due_at']}  ", "",
           f"**Bill to:** {bill_to}  "]
    if c["email"]:
        out.append(f"{c['email']}  ")
    out += ["", "| # | Description | Qty | Unit | Amount |", "|---:|---|---:|---:|---:|"]
    for l in inv["lines"]:
        qty = f"{l['quantity']:g}" + (" h" if l["time_entry_id"] else "")
        desc = l["description"].replace("|", "\\|")
        out.append(f"| {l['position']} | {desc} | {qty} | {m(l['unit_cents'])} | {m(l['amount_cents'])} |")
    out += ["", f"**Subtotal:** {m(inv['subtotal_cents'])}  "]
    if inv["tax_cents"] or inv["tax_percent"]:
        out.append(f"**Tax ({inv['tax_percent']:g}%):** {m(inv['tax_cents'])}  ")
    out.append(f"**Total:** {m(inv['total_cents'])}")
    if inv["notes"]:
        out += ["", inv["notes"]]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- summary
def customer_summary(conn, ref) -> dict:
    """Everything an agent or dashboard needs about one customer in a single call."""
    c = get_customer(conn, ref)
    invoices = list_invoices(conn, customer=c["id"])
    unbilled = list_time(conn, customer=c["id"], unbilled=True)
    return {**c,
            "contacts": list_contacts(conn, c["id"]),
            "projects": list_projects(conn, customer=c["id"]),
            "requests": list_requests(conn, customer=c["id"]),
            "open_requests": [r for r in list_requests(conn, customer=c["id"]) if r["status"] != "delivered"],
            "activity": list_activity(conn, c["id"], limit=20),
            "unbilled_minutes": sum(e["minutes"] for e in unbilled),
            "invoices": invoices,
            "outstanding_cents": sum(i["total_cents"] for i in invoices if i["status"] == "sent")}


# ---------------------------------------------------------------- GitHub sync
MARKER_RE = re.compile(r"<!-- factory-crm:((?:customer|request):[A-Za-z0-9-]+) -->")
ISSUE_FIELDS = "number,title,body,state,labels,updatedAt,url"
LABEL_STYLE = {"crm": ("5319e7", "Managed by factory_crm"), "crm:customer": ("1d76db", "Factory CRM customer"),
               "crm:request": ("0e8a16", "Factory CRM customer request")}


def gh_runner(args, input=None) -> str:
    """Default runner: invoke the real gh CLI and return stdout."""
    try:
        p = subprocess.run(["gh", *args], input=input, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        raise GhError("gh CLI not found on PATH") from None
    if p.returncode:
        raise GhError(f"gh {' '.join(args[:2])} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout


def _managed_label(name) -> bool:
    return name == "crm" or name.startswith(("crm:", "customer:", "status:"))


def _label_names(issue) -> list:
    return [l["name"] if isinstance(l, dict) else l for l in issue.get("labels") or []]


def _norm(text) -> str:
    return (text or "").replace("\r\n", "\n").strip()


def _issue_number(out) -> int:
    m = re.search(r"/issues/(\d+)", out or "")
    if not m:
        raise GhError(f"could not read issue number from gh output: {out!r}")
    return int(m[1])


class _GitHubSync:
    ENTITIES = {  # table: (statuses, closed status, status after reopen)
        "crm_customers": (CUSTOMER_STATUSES, "done", "active"),
        "crm_requests": (REQUEST_STATUSES, "delivered", "in_progress"),
    }

    def __init__(self, conn, repo, run, dry_run, gh_project, pull, include_private):
        self.conn, self.repo, self.run, self.dry = conn, repo, run, dry_run
        self.gh_project, self.pull, self.private = gh_project, pull, include_private
        self.overrides = {}
        self.report = {"repo": repo, "dry_run": dry_run, "created": 0, "updated": 0, "unchanged": 0,
                       "pulled": 0, "comments": 0, "actions": [], "warnings": []}

    def gh(self, args, input=None, write=False):
        if write and self.dry:
            return ""
        return self.run(list(args), input)

    def act(self, msg):
        self.report["actions"].append(msg)

    def load(self):
        issues = json.loads(self.gh(["issue", "list", "--repo", self.repo, "--label", "crm", "--state", "all",
                                     "--limit", "1000", "--json", ISSUE_FIELDS]) or "[]")
        self.issues = {i["number"]: i for i in issues}
        self.by_marker = {}
        for i in sorted(issues, key=lambda i: i["number"]):
            m = MARKER_RE.search(i.get("body") or "")
            if m:
                self.by_marker.setdefault(m[1], i)
        labels = json.loads(self.gh(["label", "list", "--repo", self.repo, "--limit", "1000", "--json", "name"]) or "[]")
        self.labels = {l["name"] for l in labels}

    def find(self, number, key):
        if number:
            issue = self.issues.get(number)
            if issue is None:
                try:
                    issue = json.loads(self.gh(["issue", "view", str(number), "--repo", self.repo, "--json", ISSUE_FIELDS]))
                except (GhError, ValueError):
                    issue = None
            if issue is not None and (m := MARKER_RE.search(issue.get("body") or "")) and m[1] == key:
                return issue
        return self.by_marker.get(key)

    def ensure_labels(self, names):
        for name in names:
            if name in self.labels:
                continue
            color, desc = LABEL_STYLE.get(name) or (("c5def5", "Factory CRM customer") if name.startswith("customer:")
                                                   else ("fbca04", "Factory CRM status"))
            self.gh(["label", "create", name, "--repo", self.repo, "--color", color, "--description", desc, "--force"],
                    write=True)
            self.labels.add(name)
            self.act(f"label {name}: create")

    # -- pull
    def pull_entity(self, table, row, issue, what):
        statuses, closed_status, reopen_status = self.ENTITIES[table]
        labels = _label_names(issue)
        state = issue["state"].lower()
        remote = next((l[7:] for l in labels if l.startswith("status:") and l[7:] in statuses), None)
        new = None
        if remote and row["gh_status"] and remote != row["gh_status"]:
            new = remote
        elif row["gh_state"] and state != row["gh_state"]:
            new = closed_status if state == "closed" else reopen_status
        customer_id = row["id"] if table == "crm_customers" else row["customer_id"]
        request_id = row["id"] if table == "crm_requests" else None
        if new and new != row["status"]:
            self.report["pulled"] += 1
            self.act(f"{what}: status {row['status']} -> {new} (from GitHub #{issue['number']})")
            self.overrides[(table, row["id"])] = new
            if not self.dry:
                with self.conn:
                    self.conn.execute(f"UPDATE {table} SET status = ?, updated_at = ? WHERE id = ?", (new, _now(), row["id"]))
                    _log(self.conn, customer_id, "status", f"{what} status {row['status']} -> {new} (GitHub #{issue['number']})",
                         author="github", request_id=request_id)
        if issue.get("updatedAt") and issue["updatedAt"] == row["gh_updated_at"]:
            return
        data = json.loads(self.gh(["issue", "view", str(issue["number"]), "--repo", self.repo, "--json", "comments,updatedAt"]) or "{}")
        fresh = 0
        for c in data.get("comments") or []:
            cid = str(c.get("id") or c.get("url") or "")
            if not cid or self.conn.execute("SELECT 1 FROM crm_activity WHERE github_comment_id = ?", (cid,)).fetchone():
                continue
            fresh += 1
            if not self.dry:
                login = (c.get("author") or {}).get("login") or "unknown"
                with self.conn:
                    _log(self.conn, customer_id, "comment", c.get("body") or "", author=f"github:{login}",
                         request_id=request_id, github_comment_id=cid, created_at=c.get("createdAt"))
        if fresh:
            self.report["comments"] += fresh
            self.act(f"{what}: {fresh} new comment(s) from #{issue['number']}")
        if not self.dry:
            with self.conn:
                self.conn.execute(f"UPDATE {table} SET gh_updated_at = ? WHERE id = ?", (data.get("updatedAt"), row["id"]))

    # -- push
    def push(self, table, row, key, title, body, labels, closed, what):
        issue = self.find(row["github_issue"], key)
        self.ensure_labels(labels)
        changed = True
        if issue is None:
            self.report["created"] += 1
            self.act(f"{what}: create issue{' (closed)' if closed else ''}")
            if self.dry:
                return
            args = ["issue", "create", "--repo", self.repo, "--title", title, "--body-file", "-"]
            for l in labels:
                args += ["--label", l]
            url = self.gh(args, input=body, write=True).strip()
            number = _issue_number(url)
            if closed:
                self.gh(["issue", "close", str(number), "--repo", self.repo], write=True)
            if self.gh_project:
                owner, _, num = self.gh_project.partition("/")
                try:
                    self.gh(["project", "item-add", num, "--owner", owner, "--url", url], write=True)
                except GhError as e:
                    self.report["warnings"].append(f"could not add #{number} to project {self.gh_project}: {e}")
        else:
            number = issue["number"]
            args, changes = ["issue", "edit", str(number), "--repo", self.repo], []
            if issue.get("title") != title:
                args += ["--title", title]; changes.append("title")
            if _norm(issue.get("body")) != _norm(body):
                args += ["--body-file", "-"]; changes.append("body")
            have, want = set(_label_names(issue)), set(labels)
            add, remove = sorted(want - have), sorted(l for l in have - want if _managed_label(l))
            if add:
                args += ["--add-label", ",".join(add)]; changes.append("+" + ",".join(add))
            if remove:
                args += ["--remove-label", ",".join(remove)]; changes.append("-" + ",".join(remove))
            if len(args) > 5:
                self.gh(args, input=body if "body" in changes else None, write=True)
            if closed != (issue["state"].lower() == "closed"):
                self.gh(["issue", "close" if closed else "reopen", str(number), "--repo", self.repo], write=True)
                changes.append("close" if closed else "reopen")
            changed = bool(changes)
            if changed:
                self.report["updated"] += 1
                self.act(f"{what}: update #{number} ({' '.join(changes)})")
            else:
                self.report["unchanged"] += 1
        if not self.dry:
            sets = "github_issue = ?, gh_state = ?, gh_status = ?, gh_synced_at = ?" + (", gh_updated_at = NULL" if changed else "")
            with self.conn:
                self.conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?",
                                  (number, "closed" if closed else "open", row["status"], _now(), row["id"]))

    def status_of(self, table, row):
        return self.overrides.get((table, row["id"]), row["status"])

    def customer_issue(self, c, status):
        projects = list_projects(self.conn, customer=c["id"])
        requests = list_requests(self.conn, customer=c["id"])
        body = [f"**Status:** {status}"]
        if c["company"]:
            body.append(f"**Company:** {c['company']}")
        if c["tags"]:
            body.append(f"**Tags:** {', '.join(c['tags'])}")
        if self.private:  # off by default: tracking issues may live in a public repo
            body += [f"**{k.title()}:** {c[k]}" for k in ("email", "phone") if c[k]]
            body += ["**Contact:** " + " ".join(v for v in (k["name"], k["role"], k["email"], k["phone"]) if v)
                     for k in list_contacts(self.conn, c["id"])]
            if c["notes"]:
                body += ["", c["notes"]]
        if projects:
            body += ["", "### Projects"] + [f"- `{p['slug']}` - {p['name']} ({p['kind']}, {p['status']}) - `{p['repo_path']}`"
                                            for p in projects]
        if requests:
            body += ["", "### Requests"] + [f"- {r['title']} ({self.status_of('crm_requests', r)})" for r in requests]
        body += ["", "_Managed by factory_crm: edit in the Factory. Status labels, open/closed state and comments sync back._",
                 f"<!-- factory-crm:customer:{c['slug']} -->"]
        return f"[customer] {c['name']}", "\n".join(body)

    def request_issue(self, r, c, status):
        p = get_project(self.conn, r["project_id"]) if r["project_id"] else None
        body = [f"**Customer:** {c['name']}" + (f" (#{c['github_issue']})" if c.get("github_issue") else ""),
                f"**Status:** {status}"]
        if p:
            body.append(f"**Project:** `{p['slug']}` ({p['kind']}) - `{p['repo_path']}`")
        if r["task_id"] is not None:
            body.append(f"**Task:** {r['task_id']}")
        if r["body"]:
            body += ["", r["body"]]
        body += ["", "_Managed by factory_crm: edit in the Factory. Status labels, open/closed state and comments sync back._",
                 f"<!-- factory-crm:request:{r['uid']} -->"]
        return f"[request] {c['name']}: {r['title']}", "\n".join(body)

    def sync(self):
        self.load()
        customers = list_customers(self.conn)
        requests = list_requests(self.conn)
        if self.pull:
            for c in customers:
                issue = self.find(c["github_issue"], f"customer:{c['slug']}")
                if issue:
                    self.pull_entity("crm_customers", c, issue, f"customer {c['slug']}")
            for r in requests:
                issue = self.find(r["github_issue"], f"request:{r['uid']}")
                if issue:
                    self.pull_entity("crm_requests", r, issue, f"request {r['id']}")
        for c in list_customers(self.conn):
            status = self.status_of("crm_customers", c)
            c = {**c, "status": status}
            title, body = self.customer_issue(c, status)
            labels = ["crm", "crm:customer", f"customer:{c['slug']}", f"status:{status}"]
            self.push("crm_customers", c, f"customer:{c['slug']}", title, body, labels, status == "done",
                      f"customer {c['slug']}")
        customers = {c["id"]: c for c in list_customers(self.conn)}
        for r in list_requests(self.conn):
            status = self.status_of("crm_requests", r)
            r, c = {**r, "status": status}, customers[r["customer_id"]]
            title, body = self.request_issue(r, c, status)
            labels = ["crm", "crm:request", f"customer:{c['slug']}", f"status:{status}"]
            self.push("crm_requests", r, f"request:{r['uid']}", title, body, labels, status == "delivered",
                      f"request {r['id']}")
        return self.report


def sync_github(conn, *, repo=None, dry_run=False, runner=None, gh_project=None, pull=True, include_private=None) -> dict:
    """Mirror customers and requests to GitHub issues and pull status changes and comments back.

    repo:       owner/name; default $FACTORY_CRM_REPO, setting github.repo, then Choaterboater/Factory.
    gh_project: optional 'owner/number' GitHub Project new issues are added to ($FACTORY_CRM_GH_PROJECT, github.project).
    include_private: put email/phone/notes/contacts in issue bodies (setting github.include_private; default off).
    runner:     callable(args, input) -> stdout, defaults to the gh CLI. dry_run reads GitHub but writes nothing.
    """
    repo = repo or os.environ.get("FACTORY_CRM_REPO") or get_setting(conn, "github.repo") or DEFAULT_REPO
    gh_project = gh_project or os.environ.get("FACTORY_CRM_GH_PROJECT") or get_setting(conn, "github.project")
    if gh_project and not re.fullmatch(r"[^/\s]+/\d+", gh_project):
        raise CRMError(f"GitHub project must look like owner/number, got {gh_project!r}")
    if include_private is None:
        include_private = get_setting(conn, "github.include_private", "0").lower() in ("1", "true", "yes")
    return _GitHubSync(conn, repo, runner or gh_runner, dry_run, gh_project, pull, include_private).sync()


# ---------------------------------------------------------------- CLI
def _table(rows, cols):
    if not rows:
        print("(none)")
        return
    data = [[("" if r.get(c) is None else ", ".join(r[c]) if isinstance(r.get(c), list) else str(r[c])) for c in cols]
            for r in rows]
    widths = [max(len(c), *(len(d[i]) for d in data)) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)).rstrip())
    for d in data:
        print("  ".join(v.ljust(w) for v, w in zip(d, widths)).rstrip())


def _show_customer(s):
    print(f"{s['name']} [{s['slug']}]  status={s['status']}  issue={s['github_issue'] or '-'}")
    for k in ("company", "email", "phone"):
        if s[k]:
            print(f"  {k}: {s[k]}")
    if s["tags"]:
        print(f"  tags: {', '.join(s['tags'])}")
    if s["hourly_rate_cents"]:
        print(f"  rate: {format_money(s['hourly_rate_cents'])}/h")
    if s["notes"]:
        print(f"  notes: {s['notes']}")
    print(f"  unbilled: {s['unbilled_minutes']} min   outstanding: {format_money(s['outstanding_cents'])}")
    for title, rows, cols in (("Contacts", s["contacts"], ["id", "name", "role", "email", "phone"]),
                              ("Projects", s["projects"], ["id", "slug", "kind", "status", "repo_path"]),
                              ("Requests", s["requests"], ["id", "status", "title", "project_slug", "task_id", "github_issue"]),
                              ("Invoices", s["invoices"], ["number", "status", "total_cents", "due_at"]),
                              ("Recent activity", s["activity"], ["created_at", "kind", "author", "body"])):
        print(f"\n{title}:")
        _table(rows, cols)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="factory_crm", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="SQLite path (default: $FACTORY_HOME/factory.db)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    sub = ap.add_subparsers(dest="group", required=True)

    cust = sub.add_parser("customer").add_subparsers(dest="cmd", required=True)
    a = cust.add_parser("add"); a.add_argument("name")
    for f in ("slug", "company", "email", "phone", "notes", "rate"):
        a.add_argument(f"--{f}")
    a.add_argument("--status", default="lead", choices=CUSTOMER_STATUSES); a.add_argument("--tag", action="append", default=[])
    a = cust.add_parser("list"); a.add_argument("--status", choices=CUSTOMER_STATUSES); a.add_argument("--tag"); a.add_argument("--search")
    a = cust.add_parser("show"); a.add_argument("ref")
    a = cust.add_parser("update"); a.add_argument("ref")
    for f in ("name", "company", "email", "phone", "notes", "rate", "tags"):
        a.add_argument(f"--{f}")
    a.add_argument("--status", choices=CUSTOMER_STATUSES)

    con = sub.add_parser("contact").add_subparsers(dest="cmd", required=True)
    a = con.add_parser("add"); a.add_argument("customer"); a.add_argument("name")
    for f in ("email", "phone", "role", "notes"):
        a.add_argument(f"--{f}", default="")
    a = con.add_parser("list"); a.add_argument("customer")

    proj = sub.add_parser("project").add_subparsers(dest="cmd", required=True)
    a = proj.add_parser("add"); a.add_argument("customer"); a.add_argument("name")
    a.add_argument("--kind", required=True, help=f"template id, e.g. {', '.join(PROJECT_KINDS)}")
    a.add_argument("--slug"); a.add_argument("--status", default="planned", choices=PROJECT_STATUSES); a.add_argument("--description", default="")
    a = proj.add_parser("list"); a.add_argument("--customer"); a.add_argument("--status", choices=PROJECT_STATUSES)
    a = proj.add_parser("update"); a.add_argument("ref", help="id or customer/project")
    a.add_argument("--name"); a.add_argument("--kind"); a.add_argument("--description"); a.add_argument("--status", choices=PROJECT_STATUSES)

    req = sub.add_parser("request").add_subparsers(dest="cmd", required=True)
    a = req.add_parser("add"); a.add_argument("customer"); a.add_argument("title"); a.add_argument("--body", default=""); a.add_argument("--project")
    a = req.add_parser("list"); a.add_argument("--customer"); a.add_argument("--status", choices=REQUEST_STATUSES)
    a = req.add_parser("show"); a.add_argument("ref")
    a = req.add_parser("update"); a.add_argument("ref"); a.add_argument("--status", choices=REQUEST_STATUSES)
    a.add_argument("--title"); a.add_argument("--body"); a.add_argument("--project"); a.add_argument("--task", type=int)

    note = sub.add_parser("note").add_subparsers(dest="cmd", required=True)
    a = note.add_parser("add"); a.add_argument("customer"); a.add_argument("text"); a.add_argument("--author", default="human")
    a.add_argument("--project"); a.add_argument("--request")
    a = note.add_parser("list"); a.add_argument("customer", nargs="?"); a.add_argument("--limit", type=int, default=50)

    tm = sub.add_parser("time").add_subparsers(dest="cmd", required=True)
    a = tm.add_parser("log"); a.add_argument("project", help="id, slug or customer/project"); a.add_argument("duration", help="90, 1h30m, 1.5h, 1:30")
    a.add_argument("--customer"); a.add_argument("--actor", default="human"); a.add_argument("--desc", default="")
    a.add_argument("--kind", choices=ACTOR_KINDS, help="default: human if --actor is human, else agent")
    a.add_argument("--request"); a.add_argument("--date"); a.add_argument("--rate")
    a = tm.add_parser("list"); a.add_argument("--customer"); a.add_argument("--project"); a.add_argument("--unbilled", action="store_true")

    inv = sub.add_parser("invoice").add_subparsers(dest="cmd", required=True)
    a = inv.add_parser("create"); a.add_argument("customer")
    a.add_argument("--item", action="append", default=[], help='fixed line "Description=amount" (repeatable)')
    a.add_argument("--rate", help="hourly rate for entries without their own"); a.add_argument("--project")
    a.add_argument("--since"); a.add_argument("--until"); a.add_argument("--tax", type=float, default=0.0)
    a.add_argument("--no-time", action="store_true"); a.add_argument("--notes", default=""); a.add_argument("--due-days", type=int, default=30)
    a = inv.add_parser("show"); a.add_argument("ref"); a.add_argument("--out", help="write Markdown to this file")
    a = inv.add_parser("list"); a.add_argument("--customer"); a.add_argument("--status", choices=INVOICE_STATUSES)
    a = inv.add_parser("status"); a.add_argument("ref"); a.add_argument("status", choices=INVOICE_STATUSES)
    a = inv.add_parser("delete"); a.add_argument("ref")

    s = sub.add_parser("sync", help="mirror customers and requests to GitHub issues")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--repo"); s.add_argument("--project", help="owner/number")
    s.add_argument("--no-pull", action="store_true"); s.add_argument("--include-private", action="store_true", default=None)

    cfg = sub.add_parser("config").add_subparsers(dest="cmd", required=True)
    a = cfg.add_parser("get"); a.add_argument("key")
    a = cfg.add_parser("set"); a.add_argument("key"); a.add_argument("value", nargs="?", help="omit to unset")

    args = ap.parse_args(argv)
    conn = connect(args.db)
    try:
        return _dispatch(conn, args)
    except CRMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def _dispatch(conn, a):
    out = lambda obj: print(json.dumps(obj, indent=2, default=str))
    g, cmd = a.group, getattr(a, "cmd", None)
    money = lambda v: None if v in (None, "") else parse_money(v)
    if g == "customer":
        if cmd == "add":
            r = add_customer(conn, a.name, slug=a.slug, company=a.company or "", email=a.email or "", phone=a.phone or "",
                             status=a.status, tags=[t for tag in a.tag for t in tag.split(",")], notes=a.notes or "",
                             hourly_rate_cents=money(a.rate) or 0)
            out(r) if a.json else print(f"added customer {r['slug']} (id {r['id']})")
        elif cmd == "list":
            rows = list_customers(conn, status=a.status, tag=a.tag, search=a.search)
            out(rows) if a.json else _table(rows, ["id", "slug", "name", "status", "company", "tags", "github_issue"])
        elif cmd == "show":
            s = customer_summary(conn, a.ref)
            out(s) if a.json else _show_customer(s)
        elif cmd == "update":
            r = update_customer(conn, a.ref, name=a.name, company=a.company, email=a.email, phone=a.phone, notes=a.notes,
                                status=a.status, tags=a.tags, hourly_rate_cents=money(a.rate))
            out(r) if a.json else print(f"updated customer {r['slug']}")
    elif g == "contact":
        if cmd == "add":
            r = add_contact(conn, a.customer, a.name, email=a.email, phone=a.phone, role=a.role, notes=a.notes)
            out(r) if a.json else print(f"added contact {r['name']} (id {r['id']})")
        else:
            rows = list_contacts(conn, a.customer)
            out(rows) if a.json else _table(rows, ["id", "name", "role", "email", "phone"])
    elif g == "project":
        if cmd == "add":
            r = add_project(conn, a.customer, a.name, a.kind, slug=a.slug, status=a.status, description=a.description)
            out(r) if a.json else print(f"added project {r['customer_slug']}/{r['slug']} -> {r['repo_path']}")
        elif cmd == "list":
            rows = list_projects(conn, customer=a.customer, status=a.status)
            out(rows) if a.json else _table(rows, ["id", "customer_slug", "slug", "kind", "status", "repo_path"])
        else:
            r = update_project(conn, a.ref, name=a.name, kind=a.kind, status=a.status, description=a.description)
            out(r) if a.json else print(f"updated project {r['customer_slug']}/{r['slug']}")
    elif g == "request":
        if cmd == "add":
            r = add_request(conn, a.customer, a.title, body=a.body, project=a.project)
            out(r) if a.json else print(f"added request {r['id']} for {r['customer_slug']}")
        elif cmd == "list":
            rows = list_requests(conn, customer=a.customer, status=a.status)
            out(rows) if a.json else _table(rows, ["id", "customer_slug", "status", "title", "project_slug", "task_id", "github_issue"])
        elif cmd == "show":
            r = get_request(conn, a.ref)
            out(r) if a.json else [print(f"{k}: {v}") for k, v in r.items()]
        else:
            r = update_request(conn, a.ref, status=a.status, title=a.title, body=a.body, project=a.project, task_id=a.task)
            out(r) if a.json else print(f"updated request {r['id']} ({r['status']})")
    elif g == "note":
        if cmd == "add":
            r = add_note(conn, a.customer, a.text, author=a.author, project=a.project, request=a.request)
            out(r) if a.json else print(f"noted ({r['id']})")
        else:
            rows = list_activity(conn, a.customer, limit=a.limit)
            out(rows) if a.json else _table(rows, ["created_at", "customer_id", "kind", "author", "body"])
    elif g == "time":
        if cmd == "log":
            r = log_time(conn, a.project, a.duration, customer=a.customer, actor=a.actor, actor_kind=a.kind,
                         description=a.desc, request=a.request, work_date=a.date, rate_cents=money(a.rate))
            out(r) if a.json else print(f"logged {r['minutes']} min ({r['actor']}, {r['actor_kind']})")
        else:
            rows = list_time(conn, customer=a.customer, project=a.project, unbilled=True if a.unbilled else None)
            out(rows) if a.json else _table(rows, ["id", "work_date", "project_slug", "minutes", "actor", "description", "invoice_id"])
    elif g == "invoice":
        if cmd == "create":
            items = []
            for it in a.item:
                desc, sep, amount = it.rpartition("=")
                if not sep:
                    raise CRMError(f'item must look like "Description=amount", got {it!r}')
                items.append((desc, parse_money(amount)))
            r = create_invoice(conn, a.customer, items=items, include_time=not a.no_time, project=a.project, since=a.since,
                               until=a.until, rate_cents=money(a.rate), tax_percent=a.tax, notes=a.notes, due_days=a.due_days)
            out(r) if a.json else print(f"drafted {r['number']}: {format_money(r['total_cents'], r['currency'])}")
        elif cmd == "show":
            md = render_invoice(conn, a.ref)
            if a.out:
                Path(a.out).write_text(md, encoding="utf-8")
                print(f"wrote {a.out}")
            else:
                out(get_invoice(conn, a.ref)) if a.json else print(md, end="")
        elif cmd == "list":
            rows = list_invoices(conn, customer=a.customer, status=a.status)
            out(rows) if a.json else _table(rows, ["number", "customer_slug", "status", "total_cents", "issued_at", "due_at"])
        elif cmd == "status":
            r = set_invoice_status(conn, a.ref, a.status)
            out(r) if a.json else print(f"{r['number']} is {r['status']}")
        else:
            delete_invoice(conn, a.ref)
            print(f"deleted {a.ref}")
    elif g == "sync":
        rep = sync_github(conn, repo=a.repo, dry_run=a.dry_run, gh_project=a.project, pull=not a.no_pull,
                          include_private=a.include_private)
        if a.json:
            out(rep)
        else:
            for line in rep["actions"]:
                print(("[dry-run] " if rep["dry_run"] else "") + line)
            for w in rep["warnings"]:
                print(f"warning: {w}")
            print(f"{rep['repo']}: created {rep['created']}, updated {rep['updated']}, unchanged {rep['unchanged']}, "
                  f"pulled {rep['pulled']} status change(s), {rep['comments']} comment(s)")
    elif g == "config":
        if cmd == "get":
            print(get_setting(conn, a.key, ""))
        else:
            set_setting(conn, a.key, a.value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
