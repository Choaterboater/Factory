# Software Factory v2: plan

Goal: a local software factory that keeps helping with the owner's work. Named specialist agents build
apps, scripts, APIs and MCP servers, manage customers, work on their own schedules and get smarter over
time. It runs from `D:\factory` (a clone of this repo, `FACTORY_HOME=D:\factory`), uses a web dashboard
as its only UI, and gives agents full access with no security gates (the owner's explicit choice).

Patterns borrowed (see [docs/research/](docs/research/)):

- [Paperclip](docs/research/paperclip.md): org chart, goals → tasks, heartbeats, budgets.
- [DOT Deck](docs/research/dot-deck.md): roles in config, a daemon, git-worktree dispatch, cron and live status.
- [OpenClaw](docs/research/openclaw.md): persona plus persistent memory plus a skills folder per agent.
- claude-mem: post-run memory compression.

## Layers (stacked PRs)

| Layer | Scope | Status |
|---|---|---|
| A. Core | `factory/` package, SQLite data layer, engine registry + fallback, named agents, prompt builder, SVG icons, CLI, research notes | this PR |
| B. Templates + CRM | 8 golden-path templates (web app, Electron, FastAPI, Node API, MCP TS/Py, PowerShell, Python CLI). CRM: customers, contacts, projects, requests, time and invoices synced to GitHub issues | Done in #8 (CRM) and #9 (templates); this PR moves them into the package as `factory.crm` (`factory crm ...`, `crm_*` tables in the same `factory.db`, [docs/crm.md](docs/crm.md)) and `factory.templates` (`factory templates list\|verify`, `factory new`), with root shims kept |
| C. Autonomy + UI | Daemon (heartbeats, cron, task queue, git-worktree dispatch, PR + auto-merge); learning loop (reflection → MEMORY.md, skill promotion, scorecards); FastAPI + htmx + SSE dashboard; Windows installer; e2e demo. Ports PR #1's `loop.py` assembly line, `research.py`, `github.py` and GUI ideas | done (this PR) |

## Layer A design

- **Package** `factory/`:
  - `config` (paths under FACTORY_HOME)
  - `db` (sqlite3 + numbered migrations)
  - `engines/` (adapters, harnesses.json registry, fallback)
  - `agents` (loader, prompt builder, role routing)
  - `roster` (default team)
  - `icons` (SVG avatars)
  - `runner` (run an agent: prompt → engine chain → runs rows → status/spend)
  - `scanner` (the original repo scout, unchanged behavior)
  - `crm` and `templates` (layer B, moved in from the root; `factory crm`, `factory templates`, `factory new`)
  - `cli`

  `factory.py`, `factory_crm.py` and `factory_templates.py` are shims, so the old root commands keep working.
  Tests import `tests/_home.py` first so they run against a temp FACTORY_HOME.
- **Database** `factory.db`:
  - Migration 1 creates `agents`, `tasks` and `runs`.
  - Later layers call `db.register_migration(version, name, sql)`: CRM uses 100+, scheduling 200+.
  - Agent renames cascade to tasks and runs.
- **Engines**:
  - `Engine.run(prompt, cwd, model, timeout, env) -> EngineResult` (exit code, output, error, duration, cost, usage, status).
  - Claude (default, `opus`), Codex and Copilot adapters parse each CLI's JSON output for tokens and cost. Other CLIs are spec-driven from harnesses.json.
  - `run_with_fallback` walks the chain, skipping missing CLIs and engines restricted to other roles.
- **Agents**:
  - Agents are folders, not rows, so they can be edited by hand and reviewed in git. The DB keeps runtime state (status, heartbeat, spend).
  - `find_best_agent` routes work by specialty and role overlap.
  - `agent_for_role` maps assembly-line roles to agents.
- **Icons**: a deterministic SVG per name and role (gradient, dot pattern, role emblem, initial badge). An optional AI image provider hook (`FACTORY_ICON_PROVIDER` / `FACTORY_ICON_CMD`) writes `icon.png`.

## Absorbed from draft PR #1 (`build-runs`)

| PR #1 file | Where it lives now |
|---|---|
| `harnesses.json` (9 harnesses + per-step fallback) | `factory/engines/harnesses.json` registry and fallback `order`. Codex keeps the stronger bypass flag. Claude/Codex/Copilot keep their JSON-parsing adapters |
| `agent.py` (Claude Managed Agent + spend cap) | `factory/engines/managed.py`, engine `claude-managed`. Tool confirmations are auto-allowed and outputs are extracted into the run's cwd |
| `pipeline.json` roles and prompts | Agent `roles` plus SKILL.md skills with the PASS/FAIL verdict contract. researcher→Scout, reverse engineer→Lens, planner→Atlas, builder→Forge/Bolt/Relay/Shell, tester/reviewer/bug hunter→Sentinel, fixer→**Patch** (new), shipper→**Herald** (new) |
| `loop.py` (assembly line) | `factory/pipeline.py` + `factory/pipeline.json`. Same roles, prompts, PASS/FAIL verdicts and fix rounds, plus template scaffolding, gates, git worktrees, Herald's PR + auto-merge and Ledger's CRM updates |
| `research.py` | `factory/research.py` (`factory research`), and Scout's scheduled job |
| `github.py` | `factory/github.py`: worktrees, commit/push/PR/auto-merge, publish, findings as issues |
| `gui.py`/`gui.html` | `factory/web/` dashboard: the Builds timeline lanes, the Pipeline editor, Trending and Ideas |

## Layer C design

- **`state`**: layer C tables (migrations 200+):
  - `kv` holds pause, workers and backoffs.
  - `events` feeds the live log and SSE.
  - `builds` holds one row per assembly-line job with its attempts.
  - `ideas` holds what Scout files.
  - `outcomes` holds per-run results for scorecards.
  - `lessons` holds reflections for skill promotion.
  - `task_deps` holds task dependencies.
- **`taskq`**: queue on the layer A `tasks` table. Tasks have priority, assignee, dependencies
  (`task_deps`), retry time and JSON meta (goal/build/progress). `ready()` returns queued tasks whose
  dependencies are done.
- **`cron`**: a 5-field cron matcher, in local time.
- **`daemon`**: the tick loop (heartbeat → intake → cron → dispatch) and a thread pool.
  - Goals run `pipeline.run_job`; plain tasks run `runner.run_agent` once and then learn from it.
  - A goal remembers its finished steps in its meta, so a requeue after a rate limit resumes rather
    than restarting.
- **`pipeline`**: the assembly line. Every step is a run, and steps run in the goal's worktree.
- **`learning`**: reflection parsing, bounded MEMORY.md, skill promotion and scorecards.
  `route()` feeds `agent_for_role`.
- **`usage`**: spend and token rollups, rate-limit detection and per-engine backoff.
- **`web`**: FastAPI with Jinja templates, htmx and SSE (`/events`). Static CSS/JS, no build.
- **`scripts/install-windows.ps1`** + **`scripts/factory-service.ps1`**: a Scheduled Task at logon
  that supervises the daemon and dashboard, with logs in `D:\factory\logs`.

## Repo scout (v1 pipeline, kept)

`scan` → `add` → profile/tag → `build [--run]` → `report` → `serve`, plus the daily GitHub Actions scan. In
v2 Scout runs the scanner and turns promising repos into skills and templates for the other agents.
Scanner decisions still apply:

- it uses only the standard library
- profile data comes from search results and recipes from local clones, with no extra API calls
- tags are derived from topics and descriptions
- spam is filtered conservatively

## Decisions

- **Claude Code on the owner's subscription is the default engine** (`claude -p --model opus`). Others are fallbacks or per-agent choices.
- **Core is stdlib.** fastapi, uvicorn and jinja2 serve the layer C dashboard. `anthropic` is an optional extra used only by `claude-managed`.
- **Shipped work lives in this repo** under `projects/<customer>/<project>/`.
