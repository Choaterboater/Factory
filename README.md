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

Python 3.11+ and `git`, plus at least one coding CLI (`claude`, `codex`, `copilot`, ...). Log the CLIs in
once by hand: run `claude` and sign in with your subscription, then run `gh auth login`. Herald needs
`gh` to open and auto-merge PRs, and Ledger needs it to sync GitHub issues.

    git clone https://github.com/Choaterboater/Factory D:\factory
    cd D:\factory
    py -m venv .venv; .venv\Scripts\Activate.ps1
    pip install -e .            # add [managed] for the Claude Managed Agents engine
    setx FACTORY_HOME D:\factory
    factory init                # seeds agents/ and creates factory.db
    factory engines             # which engines are installed, in fallback order

**Run it always-on (Windows).**

    pwsh -File D:\factory\scripts\install-windows.ps1 -Start

The installer does the following:

1. runs `git pull` (it autostashes the agents' memory edits)
2. runs `pip install -e .` into `.venv`
3. runs `factory init`
4. registers a Scheduled Task named **Factory** that starts at logon

That task runs `scripts/factory-service.ps1` hidden. The service script keeps `factory daemon` and
`factory serve --port 8765` running and restarts either one if it exits. Logs go to `D:\factory\logs\`.

- Dashboard: <http://127.0.0.1:8765>
- Installer flags: `-Root`, `-Port`, `-NoPull`, `-NoTask`
- Stop: `Stop-ScheduledTask Factory`
- Remove: `Unregister-ScheduledTask Factory`

You can also run both by hand in two terminals: `factory daemon` and `factory serve --port 8765`.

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

### Agents per customer

Dedicate agents to customers. An agent with `customers` in its `agent.toml` only takes those
customers' work, and the factory routes those customers' builds and tasks to it first. Agents with
no customers are shared and take everyone else's work. If no agent fits, the whole team is used.

- **Tracking agents** (an account manager with a schedule): each check-in, the agent reads its
  customers' CRM records (open requests, activity, unbilled time, invoices). It writes
  `NOTE: <customer>: ...` lines, which land in that customer's activity log, plus `IDEA:` lines.
  It doesn't build anything.
- **Building agents** (pipeline roles such as `builder`, `fixer` or `reviewer`): they build and fix
  that customer's requests and learn the customer's codebase in their own `MEMORY.md`.

Set this up from the customer page in the dashboard (**Agents → Hire** or **Assign**), or from the CLI:

    factory agents new Penny --role "Account manager" --customer acme --schedule "0 9 * * 1-5"
    factory agents new Juniper --role Builder --roles builder,fixer --customer acme
    factory agents assign bolt acme globex        # unassign works the same way
    factory task "Draft a status email" --customer acme

The prompt builder combines the agent's persona, top memory, the skills that match the task, the
task itself and its context. Every run is recorded in `factory.db`, along with the agent's live
status (idle/thinking/working/...) and monthly spend.

## The daemon: agents working on their own

`factory daemon [--workers N] [--tick S] [--once]` runs forever. Every tick (15 s by default) it does
the following:

- **Heartbeats** every agent. Live status shows as Idle, Thinking, Working, Waiting or Paused.
- **Takes in requests.** Atlas turns each new CRM request into a **goal** on the task queue, and the
  request moves to `planned`.
- **Runs cron.** Each agent's `schedule` in `agent.toml` is a 5-field cron in local time:
  - Scout runs the trending scan plus research and files **ideas**.
  - Atlas turns ideas into goals when the factory is idle (`auto_ideas`).
  - Ledger syncs the CRM with GitHub.
  - Every other agent gets a check-in task, so it keeps working.
- **Dispatches** ready tasks to a worker pool. A task is ready when it is queued, its dependencies are
  done and its retry time has passed. The queue holds status, priority, assignee and dependencies.

A goal runs the whole **assembly line**, `factory/pipeline.json` (ported from PR #1), in its own
git worktree under `$FACTORY_HOME/worktrees/<customer>-<project>`:

1. It scaffolds the right template into `projects/<customer>/<project>/`.
2. The researcher and reverse engineer run, for ideas and trending repos.
3. The planner (Atlas) writes SPEC.md.
4. The specialist builder (Forge, Bolt, Relay or Shell) builds it.
5. The **gates** run the template's install/build/test commands and write GATES.md.
6. The tester and reviewer (Sentinel) write PASS/FAIL. On FAIL, Patch fixes and they check again, up
   to `rounds` times. A second look only re-checks the earlier findings; new nice-to-haves go under
   `## Later` and do not fail the build.
7. The shipper (Herald) polishes the README. The factory then commits, pushes and opens a PR into this
   repo with auto-merge.
8. Ledger marks the CRM request `delivered`, logs each agent's time and notes the PR.

How a build ends:

- `pass`: every check passed and the PR is open.
- `pass-with-notes`: gates and tests passed but the reviewer still had items after the last fix round.
  It ships, with the open items listed in the PR.
- `unshipped`: built, but the push or the PR failed (usually GitHub is signed out). Nothing is rebuilt:
  `factory ship <build>` or **Open pull request** on the build page sends it, and the daemon sends it
  on its own once `gh` is signed in again.
- `fail` / `error`: `factory retry <build>` or **Retry build** queues it again. Finished steps are kept.

A firmware build's page has a **Board** section. With the board on USB, **Flash** runs
`pio run -t upload` and then shows what the board prints; **Monitor** shows the output without
flashing. Both run on the PC the dashboard runs on, and stop when the service restarts.

The service reads `KEY=VALUE` lines from `$FACTORY_HOME\.env` (for example `GH_TOKEN=...`) when it starts.

Rate limits and budgets:

- When an engine reports a usage or rate limit, the engine is backed off until its reset time and the
  task is requeued.
- When an agent's monthly budget runs out, its tasks are blocked.
- **Pause all** (`factory pause` / `factory resume`, or the dashboard switch) stops new work.

    factory goal "Landing page for Acme's spring sale" --customer acme
    factory task "Write a backup script for D:\work" --agent shell --priority 5 [--after 12]
    factory ship 12               # open the PR for a build that could not ship
    factory retry 12              # queue a failed build again
    factory tasks                 # the queue
    factory status                # agents, queue, pause, usage
    factory ideas                 # what Scout found
    factory research "mcp servers for jira" --days 30   # last-30-days chatter (Reddit, HN, X, GitHub, ...)

**Growing smarter.**

- **Lessons.** After every run, the agent's `## Reflection` bullets are deduplicated and appended to
  its `MEMORY.md`. Once there are more than 40 lessons, the oldest are folded into a bounded `## Summary`.
- **Shared skills.** A lesson that recurs in 3 successful runs is promoted to a shared skill,
  `$FACTORY_HOME/skills/<name>/SKILL.md`, which every agent loads.
- **Scorecards.** Each agent has one: success rate, gate pass rate, fix rounds, duration and cost.
  When several agents could take a job, routing picks the best scorer.

## Chatting with agents and teamwork

Every agent is a chat. Open it from the **Chats** list in the sidebar (the dot shows its live status,
the badge shows unread replies), type, and press Enter. The message queues a top-priority chat turn,
the daemon wakes immediately, and the reply appears in the thread. While the agent works you see a
typing bubble with what it is doing right now, plus its live run log above the thread.

Tell an agent to work differently ("always write tests first", "remember Acme uses Azure", "switch to
Sonnet") and it edits its own `AGENT.md`, `MEMORY.md`, `agent.toml` or skills, then says what changed.

Agents work together through two lines in any reply:

    @delegate bolt: write the tests for the CSV loader      # queue a child task for Bolt (or "any")
    @message herald: the README needs a screenshot          # a note Herald reads on its next run

A delegated task inherits the customer, folder and priority, and its result is sent back to the
delegator's inbox. Chains stop at 3 levels. Unread inbox messages are added to the agent's next prompt.
After a daemon restart, runs left "running" are closed and their tasks re-queued (at most twice). A build
that was on the line goes back on it and picks up at its first unfinished step.

    factory chat forge "what are you working on?" --wait 300
    factory chat forge                    # show the conversation
    factory inbox forge                   # unread messages (use "you" for replies to you)
    factory msg bolt "Forge needs the API spec" --from forge

**Priority** is Low (0), Normal (5), High (10) or Urgent (50); chat turns run at 100.
**Effort** is per agent (`low`, `medium`, `high`, `xhigh`, `max`, or the engine default). It maps to
`claude --effort`, `copilot --reasoning-effort` and Codex's `model_reasoning_effort`:

    factory agents set forge --effort high --model opus --engine claude

## Dashboard

`factory serve [--port 8765] [--host 127.0.0.1]` starts the dashboard, the only UI. It is built with
FastAPI, htmx and server-sent events, so there is no frontend build step. Pages:

- **Home**: live agents, the queue and recent builds.
- **Agents**: icons, live status, current task, scorecard, memory and skills. You can edit
  persona/engine/model/effort/schedule, rename, regenerate the icon or create a new agent. Each agent
  page is a chat, with its runs, settings and lessons in the right rail.
- **Tasks**: a kanban board with priority labels, and forms for new goals and tasks. A task page
  leads with the live log of its latest run; a run page streams the engine's transcript.
- **Customers**: CRM CRUD with requests, time and invoices.
- **Projects**: links to their PRs and CI.
- **Builds**: per-role timeline lanes and their verdict files.
- **Pipeline**: an editor for the roles, prompts, agents, engines, rounds, gates and ship settings.
- **Live log**, **Trending/Catalog** (the scanner registry), **Ideas** and **Usage**.
- A **Pause all** switch in the header.

## Engines and fallback

`factory/engines/harnesses.json` is the engine registry. It lists the built-in adapters (`claude`,
`codex`, `copilot`, `claude-managed`) and spec-driven CLIs (`gemini`, `qwen-code`, `cursor-agent`,
`opencode`, `aider`, `goose`, `qwen-local`), plus an `order` that is the fallback chain. A run tries the agent's
engine first, then its `fallback` list (default: the global order). It skips CLIs that are not
installed and moves on when an engine fails. Each attempt is recorded as its own run.

Override it per install with `FACTORY_HOME/harnesses.json`. It is merged over the defaults, and
PR #1's flat format is accepted too. In the override you can add tools, reorder them, or set
`"enabled": false`.

`qwen-local` runs Qwen 4 on your own GPU through Copilot CLI's `local` provider
(`~/.copilot/providers.json` pointing at an OpenAI-compatible server such as `http://127.0.0.1:8090/v1`,
model `local/qwen4-35b-a3b`). It is free but slow, so it is not in the fallback order; pick it per
agent with `factory agents set <name> --engine qwen-local`.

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
| `serve [--port 8765]` | The agent dashboard (above), whose Trending page shows this registry. |

`GITHUB_TOKEN` is optional; it raises the search rate limit.

## Development

    pip install -e .[dev]
    python -m unittest discover -s tests

Every test module imports `tests/_home.py` first, which points FACTORY_HOME at a throwaway temp
directory, so running the suite never touches your real home (for example `D:\factory`).

`.github/workflows/factory.yml` runs the tests on every push and runs the daily scan, which commits
`registry.json` and `CATALOG.md`.
