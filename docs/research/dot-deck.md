# Research: vfarcic/dot-agent-deck

Repo: https://github.com/vfarcic/dot-agent-deck (default branch `main`, Rust).

dot-agent-deck is a terminal/desktop deck for running several coding-agent CLIs
(Claude Code, OpenCode, Pi, Codex, Devin, AGY) side by side. A background daemon
owns the agent sessions and schedules. A project declares named roles in a
TOML file. One role is the orchestrator and delegates tasks to worker roles
through files and an inbox. The deck knows each agent's live state by
installing hooks into the agent CLI's own config. It does not scrape the
screen. It can also dispatch a task into a separate git worktree and run cron
schedules.

## Key mechanisms

- **Role declaration** (`docs/orchestration-config.md`, repo's own `.dot-agent-deck.toml`).
  Project file `.dot-agent-deck.toml`:
  - Top-level keys: `worker_response_timeout_minutes` (default 120, `0` = off, 1-10080), `[features]`, and
    `[[orchestrations]]` with `name`, `default`, `extends` (inherit roles by name) and `subscribe`.
  - Each `[[orchestrations.roles]]` has `name`, `command` (e.g. `claude --model opus`), `agent`
    (`claude|opencode|pi|codex|devin|agy`), `start` (exactly one role is the orchestrator), `description`
    (the orchestrator reads it to choose a worker), `prompt_template` (standing instructions put before every
    task), `clear` (default `true` = fresh agent per task; `false` keeps the conversation), `subscribe` and
    `take_offers`.
  - `dot-agent-deck validate` requires at least 2 roles and exactly one `start = true`. Unknown keys are ignored.
- **Delegation protocol** (`docs/orchestration-delegation.md`):
  - The orchestrator runs `dot-agent-deck delegate --to <role> --task-file <f> [--supersede]`.
  - The deck writes `.dot-agent-deck/worker-task-<role>.md` (the `prompt_template`, then `## Task`, then the task
    text) and queues an inbox message.
  - The worker finishes with `work-done --task-id <id>`. Its report goes to `.dot-agent-deck/work-done-<role>.md`
    and `<role> completed task <id>` goes to the orchestrator's inbox. A worker is busy until it sends work-done.
- **Stuck/idle reporting** (`docs/idle-workers-and-notifications.md`). The orchestrator is told when a worker:
  - sent no work-done within the timeout
  - did not receive its task within 5 minutes
  - waited for input for 30 seconds
  - sat in an error for 30 seconds
  - exited without work-done
  - never started
  - hit provider quota
- **Worktree dispatch** (`docs/dispatcher-mode.md`):
  - `dot-agent-deck dispatch <name> --task|--task-file [--single|--agent|--command|--orchestration <n>]` creates
    worktree `../<repo>-dispatch-<name>` on branch `agent/dispatch-<name>`, branched from HEAD.
  - The unit reports back with `work-done --done`. Reports are wrapped in UNTRUSTED markers, capped at 4000 chars,
    with at most 20 updates.
  - On close, the worktree is removed if clean and the branch is kept. `worktree reclaim` removes only
    deck-created worktrees that are merged and clean.
- **Schedules** (`docs/scheduled-tasks.md`, `src/scheduler.rs`):
  - Stored in `~/.config/dot-agent-deck/schedules.toml` as `[[scheduled_tasks]]` with `name`, `cron`,
    `working_dir`, `command`, `prompt`, `shape` (`single|orchestration|orchestration:<name>`),
    `new_tab_per_fire` and `enabled`.
  - Cron runs in local time. 5-, 6- and 7-field expressions are accepted (`normalize_cron_expr` adds a
    seconds field). `@daily` and similar shortcuts work.
  - A fire while the previous run is still active is skipped (`SkippedStillRunning`).
  - Missed fires are not made up (`MAX_CATCHUP_SECONDS = 60`).
  - Notify events: `ConfigError`, `SkippedStillRunning`, `WorkingDirError`, `SpawnFailed`, `NotApproved`.
- **Daemon** (`docs/daemon-service.md`):
  - `daemon install` registers a systemd user unit or a launchd LaunchAgent.
  - Without that, the daemon exits about 30 seconds after the last client disconnects if no agents or schedules
    are running.
  - It logs to `daemon.log` in the state dir.
- **Status states** (`src/state.rs`, `enum SessionStatus`): `Thinking`, `Working`, `Compacting`,
  `WaitingForInput` (shown as "Needs Input"), `Idle`, `Error`, `Blocked` (quota; sticky), `Waiting` (the turn
  ended but an awaited shell or subagent is still running) and `Unknown` (serde catch-all). `DashboardStats`
  counts sessions per state.
- **Status detection** (`src/hook.rs`). The deck installs hooks into each agent's config, e.g.
  `~/.claude/settings.json` or Codex `hooks.json`. Event mapping:

  | Hook event | Status |
  | --- | --- |
  | `SessionStart` | Idle |
  | `UserPromptSubmit` | Thinking |
  | `PreToolUse` | Working |
  | `PostToolUse` | Thinking |
  | `Notification`, `PermissionRequest` | WaitingForInput |
  | `Stop` | Idle |
  | `StopFailure` | Error |
  | `PreCompact` | Compacting |
  | `PostCompact` | Thinking |

  A process scan (ShellBusy/ShellIdle) adds Working/Idle. For Codex without hooks, 3 seconds of quiet output means
  Idle.
- **Skills**: the repo ships `.claude/skills/<name>/SKILL.md` with frontmatter `name`, `description` and
  `user-invocable: true`. Some skills include helper `.sh` scripts.

## What Factory v2 adopts and how

- **Role metadata goes in `agent.toml`.** `description` maps to a `specialties` list plus a one-line summary that
  Atlas reads when routing. `prompt_template` maps to the standing job text in `AGENT.md`, put before every task
  prompt. `clear` maps to a `fresh_session` bool (default true).
- **Exactly one orchestrator.** Atlas is the only agent with `orchestrator = true`. The roster loader rejects a
  roster with zero or two orchestrators, like `validate` does.
- **Task and report files.** For each dispatch, write `worker-task.md` (AGENT.md text, then `## Task`, then the
  task body) into the run worktree. The engine leaves a `work-done.md` report there. The layer C daemon reads it
  into `runs.summary` and sets `tasks.status`.
- **Status enum for the `agents.status` column and the dashboard.** Use a subset of their states: `idle`,
  `thinking`, `working`, `waiting_input`, `blocked` (budget or quota), `error` and `offline`. Factory runs CLIs
  headless (`-p`/`exec`), so it cannot install hooks. Instead the daemon derives status from the run lifecycle:
  - process spawned: `thinking`
  - stream-json tool events from Claude/Copilot: `working`
  - exit 0: `idle`
  - non-zero exit or timeout: `error`

  SSE pushes each change to the htmx dashboard. A `DashboardStats`-style count per state goes in the header.
- **Timeout reporting.** Copy `worker_response_timeout_minutes` as an agent.toml `timeout_minutes` (default 120).
  When it passes, the run is marked `error`/`timed_out` and Atlas gets a follow-up task.
- **Worktree naming and cleanup.** Each run gets a worktree `../<repo>-<agent>-<task_id>` on branch
  `agent/<agent>/<task_id>`. After the PR merges, remove the worktree only if it is clean and merged, the same
  rule as `worktree reclaim`.
- **Cron semantics for the agent.toml `schedule`.** Use local time and accept 5-field cron. Skip a fire if the
  agent's previous scheduled run is still active, and record a `skipped_still_running` row in `runs`. Do not
  catch up missed fires after downtime.
- **Daemon lifetime.** The Factory daemon is a long-lived process. A service-install helper (Task Scheduler or
  systemd) can come later. It logs to `factory/state/daemon.log`.

## What we skip

- Trust/approval gating (`trust approve`, `NotApproved`); Factory runs with full access by design.
- The TUI/desktop UI, tabs, voice and the inbox "doorbell" protocol; Factory uses the DB queue and the dashboard.
- Hook installation into agent CLI configs. Factory infers status from headless process output.
- `subscribe`/`take_offers` pub-sub between roles. Atlas routes directly through the tasks table.
- UNTRUSTED report wrapping. Reports are internal, but we keep a size cap (about 4000 chars) on summaries stored
  in the DB.
