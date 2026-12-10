# Software Factory

A local software factory: a team of **named specialist AI agents** that build apps, scripts, APIs and
MCP servers and manage customers. They run on pluggable coding CLIs (Claude Code with Opus by default)
with full access. It also includes the original trending-repo scout, which feeds the agents new
skills. Design and roadmap: [PLAN.md](PLAN.md). Research notes: [docs/research/](docs/research/).

> **Full access by design.** Engines run with every permission prompt disabled
> (`claude --dangerously-skip-permissions`, `copilot --allow-all-tools`,
> `codex --dangerously-bypass-approvals-and-sandbox`). The owner chose this explicitly. Run it on a
> machine you trust.

## Install (D:\factory)

Python 3.11+ and `git`, plus at least one coding CLI (`claude`, `codex`, `copilot`, ...).

    git clone https://github.com/Choaterboater/Factory D:\factory
    cd D:\factory
    pip install -e .            # add [managed] for the Claude Managed Agents engine
    setx FACTORY_HOME D:\factory
    factory init                # seeds agents/ and creates factory.db
    factory engines             # which engines are installed, in fallback order

`python factory.py ...` works from a checkout without installing. All data lives under
`FACTORY_HOME`: `factory.db` (or `FACTORY_DB`), `agents/`, `projects/<customer>/<project>/`, and
the scanner's `registry.json`, `CATALOG.md` and `repos/`.

## The team

| Agent | Job | Pipeline roles |
|---|---|---|
| Atlas | Orchestrator / PM: goals → tasks, delegation | planner |
| Forge | Web and desktop apps (React/Vite, Electron) | builder |
| Bolt | APIs (FastAPI, Node/TS) | builder |
| Relay | MCP servers (TS/Python SDK) | builder |
| Shell | Scripts and CLIs (PowerShell, Python) | builder |
| Lens | Reverse engineering with REA | reverse-engineer |
| Scout | Research: runs the scanner, turns trends into skills | researcher |
| Ledger | Customer manager (CRM) | |
| Sentinel | Reviewer / QA, merges when green | tester, reviewer, security |
| Patch | Fixer and debugger | fixer |
| Herald | Releases, docs, publishing | shipper |

Each agent is a folder under `agents/<name>/`:

- `AGENT.md`: persona, job and working style
- `MEMORY.md`: persistent memory that the learning loop appends to
- `skills/<skill>/SKILL.md`: skills with name/description frontmatter
- `agent.toml`: engine, model, fallback, schedule, budget, specialties, roles and icon
- `icon.svg`: a deterministic generated avatar

Rename agents, create new ones or change their jobs freely.

    factory agents list
    factory agents show sentinel [--json]
    factory agents new Pixel --role "Icon and UI designer" --specialties svg,figma,css
    factory agents rename forge Anvil
    factory agents icon all [--provider command]      # FACTORY_ICON_CMD="... {prompt} {out}"
    factory agents role builder "an mcp server for jira"   # which agent takes this
    factory agents prompt bolt "add /health"              # show the built prompt
    factory agents run bolt "add a /health endpoint" --cwd D:\work\api [--engine codex] [--no-fallback]

The prompt builder combines the agent's persona, top memory, the skills that match the task, the
task itself and its context. Every run is recorded in `factory.db`, along with the agent's live
status (idle/thinking/working/...) and monthly spend.

## Engines and fallback

`factory/engines/harnesses.json` is the engine registry. It lists the built-in adapters (`claude`,
`codex`, `copilot`, `claude-managed`) and spec-driven CLIs (`gemini`, `qwen-code`, `cursor-agent`,
`opencode`, `aider`, `goose`), plus an `order` that is the fallback chain. A run tries the agent's
engine first, then its `fallback` list (default: the global order). It skips CLIs that are not
installed and moves on when an engine fails. Each attempt is recorded as its own run.

Override it per install with `FACTORY_HOME/harnesses.json`. It is merged over the defaults, and
PR #1's flat format is accepted too. In the override you can add tools, reorder them, or set
`"enabled": false`.

`claude-managed` runs the build in a Claude Managed Agents cloud sandbox with a grader rubric and a
spend cap (`FACTORY_MANAGED_BUDGET`, default $10). Set it up with:

    pip install -e .[managed]
    set ANTHROPIC_API_KEY=...
    factory engines setup-managed

## Customers (CRM)

`factory crm ...` manages customers, contacts, projects, requests, time and invoices. It stores them
in `crm_*` tables in the same `factory.db` and syncs them to GitHub issues. Ledger uses it. See
[docs/crm.md](docs/crm.md).

    factory crm customer add "Acme Corp" --tag web --rate 120
    factory crm request add acme-corp "Add a pricing page"
    factory crm sync --dry-run

## Golden-path templates

Eight tested starters (React/Vite web app, Electron, FastAPI, Node/TS API, MCP TS/Python, PowerShell,
Python CLI) live in `templates/`. `factory new` scaffolds one into `projects/<customer>/<project>/`
under FACTORY_HOME, plus a path-filtered CI workflow. See [templates/README.md](templates/README.md).

    factory templates list
    factory new api-fastapi --name billing-api --customer acme
    factory templates verify cli-python      # scaffold into a temp dir, install, build, test

Templates are read from the checkout, so install with `pip install -e .` (editable) rather than a
plain wheel install. The old root scripts `python factory_crm.py ...` and
`python factory_templates.py ...` still work as shims for `factory.crm` and `factory.templates`.

## Repo scout (original pipeline)

| Command | What it does |
|---|---|
| `scan [--period daily\|weekly\|monthly\|all] [--limit N] [--language L] [--topics t1,t2]` | Search GitHub for repos created in the window, most stars first, skipping forks/archived/`.github` bait. |
| `add owner/repo ...` | Add any repo by name. |
| `list [--period P]` | Registry entries with capability tags (reverse-engineering, app-building, ai-agent, mcp, ...). |
| `build [--period P] [--max N] [--max-mb MB] [--run] [--timeout-secs S]` | Shallow-clone into `repos/` and record build recipes; `--run` executes build+test and records the outcome and artifacts. |
| `report [--top N]` | Write `CATALOG.md`. |
| `serve [--port 8765]` | The current stdlib registry dashboard. Layer C replaces it with the agent dashboard. |

`GITHUB_TOKEN` is optional; it raises the search rate limit.

## Development

    pip install -e .[dev]
    python -m unittest discover -s tests

Every test module imports `tests/_home.py` first, which points FACTORY_HOME at a throwaway temp
directory, so running the suite never touches your real home (for example `D:\factory`).

`.github/workflows/factory.yml` runs the tests on every push and runs the daily scan, which commits
`registry.json` and `CATALOG.md`.
