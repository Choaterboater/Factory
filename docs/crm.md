# Factory CRM

`factory_crm.py` manages customers and the work they ask for. It is stdlib-only Python (3.9+).

- **Source of truth:** SQLite at `$FACTORY_HOME/factory.db` (falls back to the repo directory). The CRM owns only
  `crm_*` tables and creates them with idempotent migrations (`crm_schema_migrations`), so it can share the database
  with the rest of the Factory.
- **Mirror:** `sync` pushes one GitHub tracking issue per customer and per request, then pulls status changes and
  comments back.
- **Shipped work** lives in this repo under `projects/<customer-slug>/<project-slug>/` (each project's `repo_path`).

## Data model

| Table | Holds |
|---|---|
| `crm_customers` | name, slug, company, email, phone, status (`lead`/`active`/`paused`/`done`), tags, notes, hourly rate, `github_issue` |
| `crm_contacts` | people at a customer (name, email, phone, role) |
| `crm_projects` | customer, name, slug, kind (template id), status (`planned`/`active`/`paused`/`done`), `repo_path` |
| `crm_requests` | something the customer asked for: title, body, status (`new`/`planned`/`in_progress`/`delivered`), project, `task_id`, `github_issue` |
| `crm_activity` | notes, status changes, pulled GitHub comments (deduplicated by comment id) |
| `crm_time_entries` | minutes on a project (and optionally a request) by an agent or a human, optional rate, `invoice_id` once billed |
| `crm_invoices`, `crm_invoice_lines` | invoices (`draft`/`sent`/`paid`) built from unbilled time plus fixed items, with tax and totals |
| `crm_settings` | key/value config (`github.repo`, `github.project`, `github.include_private`) |

Project kinds are the template ids `web-react-vite`, `api-fastapi`, `api-node-ts`, `mcp-ts`, `mcp-python`,
`scripts-powershell`, `cli-python`, `desktop-electron`, plus `other` and any directory under `templates/`.
Money is stored as integer cents.

## Python API

Every function takes an open connection first. References accept an id, a slug (customers), `customer/project`
(projects), a uid (requests) or an invoice number. Errors raise `CRMError` (`NotFound` for missing records).

```python
import factory_crm as crm
conn = crm.connect()                                   # opens factory.db and migrates
crm.add_customer(conn, "Acme Corp", email="ops@acme.test", tags=["web"], hourly_rate_cents=12000)
crm.add_project(conn, "acme-corp", "Marketing site", "web-react-vite")
req = crm.add_request(conn, "acme-corp", "Add a pricing page", project="marketing-site")
crm.link_task(conn, req["id"], task_id=42, author="atlas")   # new -> planned
crm.log_time(conn, "acme-corp/marketing-site", "1h30m", actor="Forge")
inv = crm.create_invoice(conn, "acme-corp", items=[("Hosting setup", 25000)])
print(crm.render_invoice(conn, inv["number"]))
crm.sync_github(conn, dry_run=True)
```

| Area | Functions |
|---|---|
| Setup | `connect`, `migrate`, `default_db_path`, `get_setting`, `set_setting` |
| Customers | `add_customer`, `get_customer`, `list_customers`, `update_customer`, `set_customer_status`, `customer_summary` |
| Contacts | `add_contact`, `list_contacts` |
| Projects | `add_project`, `get_project`, `list_projects`, `update_project`, `known_kinds` |
| Requests | `add_request`, `get_request`, `list_requests`, `update_request`, `set_request_status`, `link_task` |
| Activity | `add_note`, `list_activity` |
| Time | `log_time`, `list_time`, `parse_minutes` |
| Invoices | `create_invoice`, `get_invoice`, `list_invoices`, `set_invoice_status`, `delete_invoice`, `render_invoice`, `parse_money`, `format_money` |
| GitHub | `sync_github`, `gh_runner` |

`customer_summary` returns the customer with contacts, projects, requests, open requests, recent activity, unbilled
minutes and outstanding invoice total. It is the single call agents such as Ledger and the dashboard should use.

## CLI

```
python factory_crm.py [--db PATH] [--json] <group> <command>
customer add|list|show|update      contact add|list      project add|list|update
request add|list|show|update       note add|list         time log|list
invoice create|show|list|status|delete                    sync [--dry-run]   config get|set
```

Examples:

```
python factory_crm.py customer add "Demo Customer" --tag demo --rate 100
python factory_crm.py project add demo-customer "Site" --kind web-react-vite
python factory_crm.py request add demo-customer "Landing page" --project site
python factory_crm.py request update 1 --task 42 --status planned
python factory_crm.py time log demo-customer/site 45m --actor Forge
python factory_crm.py invoice create demo-customer --item "Domain=12.50" --tax 8.25
python factory_crm.py invoice show INV-2026-0001 --out invoice.md
python factory_crm.py invoice status INV-2026-0001 sent
```

`time log` treats `--actor human` (the default) as a human and any other actor name as an agent; override with
`--kind`. Durations accept `90`, `90m`, `1h30m`, `1.5h` or `1:30`.

## GitHub sync

```
python factory_crm.py sync --dry-run          # show what would change, write nothing
python factory_crm.py sync                    # push and pull
python factory_crm.py sync --repo owner/name --project owner/7 --no-pull
```

- **Repo:** `--repo`, then `$FACTORY_CRM_REPO`, then setting `github.repo`, then `Choaterboater/Factory`.
- **GitHub Project (optional):** `--project owner/number`, `$FACTORY_CRM_GH_PROJECT` or setting `github.project`. New
  issues are added with `gh project item-add`, which needs the token's `project` scope.
- **Issues:** `[customer] <name>` and `[request] <customer>: <title>`, labeled `crm`, `crm:customer` or `crm:request`,
  `customer:<slug>` and `status:<status>`. Missing labels are created. A hidden marker
  (`<!-- factory-crm:customer:<slug> -->` / `request:<uid>`) lets sync re-adopt issues if stored numbers are lost.
- **Idempotent:** issue numbers are stored on the row; unchanged records cause no writes. Done customers and delivered
  requests are closed.
- **Pull:** a `status:*` label changed on GitHub, or an issue closed or reopened there since the last sync, updates the
  local status (closed means `done`/`delivered`; reopened means `active`/`in_progress`). New comments are copied into
  `crm_activity`. Local edits win otherwise.
- **Privacy:** `Choaterboater/Factory` is public. Email, phone, notes and contacts stay local unless you opt in with
  `--include-private` or `config set github.include_private 1`, and you should do that only for a private repo.
  Request titles and bodies are always pushed, so keep secrets out of them.

Tests use a fake `gh` runner (`test_factory_crm.py`); `sync_github(conn, runner=...)` accepts any
`callable(args, input) -> stdout`.
