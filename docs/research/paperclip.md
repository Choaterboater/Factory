# Research: paperclipai/paperclip

Repo: https://github.com/paperclipai/paperclip (default branch `master`, TypeScript, Postgres via Drizzle).

Paperclip calls itself a "control plane for autonomous AI companies". Agents
are modelled as employees in an org chart (`reportsTo`). Work is organized as
goals, then projects, then issues (tasks). Agents do not run continuously:
each one wakes for a short "heartbeat" run triggered by a timer, an
assignment, a manual ping or an automation. An adapter launches the actual
runtime (local `claude`/`codex` CLIs, a shell process, or HTTP). Every run
records status, usage and cost. Budget policies warn at a percentage and
hard-stop by pausing the agent, project or company. A board/approval layer
governs hires and strategy. Factory v2 deliberately leaves that out.

## Key mechanisms

- **Agents table / org chart** (`packages/db/src/schema/agents.ts`). Columns:
  - `name`, `role` (default `general`), `title`, `icon`, `appearance`
  - `status` (default `idle`), `lifecycleState`
  - `reportsTo` (self-FK, indexed with company), `capabilities` (text)
  - `adapterType` (default `process`), `adapterConfig` (jsonb), `runtimeConfig` (jsonb)
  - `budgetMonthlyCents`, `spentMonthlyCents`, `spendMonthUtc`
  - `pauseReason`, `pausedAt`, `errorReason`, `permissions`, `lastHeartbeatAt`, `metadata`

  Enums in `packages/shared/src/constants.ts`:
  - `AGENT_STATUSES` = `active, paused, idle, running, error, pending_approval, terminated`
  - `AGENT_ROLES` = `ceo, cto, cmo, cfo, security, engineer, designer, pm, qa, devops, researcher, general`
- **Goals, projects, issues** (`goals.ts`, `projects.ts`, `issues.ts`, `project_goals.ts`):
  - `goals`: `title`, `description`, `level` (`company|team|agent|task`), `status`
    (`planned|active|achieved|cancelled`), `parentId` (tree) and `ownerAgentId`.
  - `projects`: `goalId`, `status` (`backlog|planned|in_progress|completed|cancelled`), `leadAgentId`,
    `targetDate`, `pauseReason` and `executionWorkspacePolicy`.
  - `issues`: `projectId`, `goalId`, `parentId` (sub-issues), `title`, `description`, `status` (`backlog, todo,
    in_progress, in_review, done, blocked, cancelled`), `priority` (`critical|high|medium|low`), a single
    `assigneeAgentId`, `checkoutRunId`/`executionRunId`/`executionLockedAt` (atomic checkout lock), claim lease
    fields (`claimLeaseExpiresAt`, `claimAttemptCount`), `createdByAgentId`, `originRunId`, `requestDepth` and
    `billingCode`.
- **Heartbeats** (`docs/agents-runtime.md`, `server/src/services/heartbeat-policy.ts`,
  `packages/db/src/schema/heartbeat_runs.ts`, `doc/heartbeat-internals.md`):
  - Wake sources: `timer`, `assignment`, `on_demand`, `automation`. Wakeups that arrive while the agent is
    running are coalesced, not run twice.
  - Per-agent `runtimeConfig.heartbeat`: `enabled`, `intervalSec` (0 = off), `wakeOnAssignment`,
    `wakeOnOnDemand`, `wakeOnAutomation` (the wake flags default to true).
  - Adapter limits: `cwd`, `timeoutSec`, `graceSec` (time between timeout/cancel and force-kill), `promptTemplate`
    with `{{agent.id}}`/`{{agent.name}}` variables.
  - `heartbeat_runs` columns: `agentId`, `issueId`, `invocationSource`, `triggerDetail`, `status`, `startedAt`,
    `finishedAt`, `error`, `exitCode`, `signal`, `usageJson`, `resultJson` and `wakeupRequestId`.
  - `HEARTBEAT_RUN_STATUSES` = `queued, scheduled_retry, running, succeeded, interrupted, failed, cancelled,
    timed_out`. `RUN_LIVENESS_STATES` = `completed, advanced, plan_only, empty_response, blocked, failed,
    needs_followup`.
  - Session IDs are stored, so the next heartbeat resumes the same CLI session. Operators can reset a session when
    it drifts.
- **Cost tracking** (`packages/db/src/schema/cost_events.ts`). One row per usage, linked to
  `agentId`/`issueId`/`projectId`/`goalId`/`heartbeatRunId`. Columns: `provider`, `model`, `inputTokens`,
  `cachedInputTokens`, `outputTokens`, `costCents` (numeric), `billingType`, `costStatus` (`reported`/`unpriced`)
  and `occurredAt`.
- **Budgets** (`packages/db/src/schema/budget_policies.ts`, `server/src/services/budgets.ts`):
  - Policy columns: `scopeType` (`company|agent|project`), `scopeId`, `metric` (`billed_cents`), `windowKind`
    (`calendar_month_utc|lifetime`), `amount`, `warnPercent` (default 80), `hardStopEnabled` (default true),
    `unpricedUsagePolicy` (default `block`) and `notifyEnabled`.
  - `budgets.ts` returns `"warning"` once spend reaches `amount * warnPercent / 100`.
  - `hardStopReached` blocks new provider work and holds the scope with `pauseReason = "budget"`.
  - The simpler per-agent `budgetMonthlyCents`/`spentMonthlyCents` columns also exist.
- **Adapters** (`docs/agents-runtime.md`, `AGENT_ADAPTER_TYPES`): `process`, `http`, `claude_local`,
  `codex_local`, `opencode_local`, `gemini_local`, `cursor`, `pi_local`, `hermes_*`, `openclaw_gateway` and
  others. Each lives in `packages/adapters/<name>/`. Local CLI adapters assume the CLI is installed and logged in,
  and run unsandboxed on the host.
- **Agent config as a document** (`doc/agent-configuration-yaml.md`): `apiVersion: paperclip/v1`, `kind: Agent`,
  and `spec.{name, role, reportsTo, adapterType, adapterConfig.{model,cwd,env},
  runtimeConfig.heartbeat.{enabled,intervalSec}, budgetMonthlyCents, instructions.{mode,entryFile: AGENTS.md},
  skills[]}`.
- **Governance** (`packages/db/src/schema/approvals.ts`, `doc/AGENT-LIFECYCLE.md`): an `approvals` table (`type`,
  `requestedByAgentId`, `status` pending, `payload`, `decisionNote`). Hires can sit in `pending_approval`, and
  CEO strategy is approved by the "board".

## What Factory v2 adopts and how

- **Org chart.** Add `reports_to = "atlas"` in each specialist's `agent.toml` and a nullable `reports_to` column
  on `agents`. Atlas has none. The dashboard can draw the tree. Atlas escalates blocked work upward along this
  chain.
- **Goal, project and task hierarchy.** The `tasks` table gets `parent_id` (subtasks), `project`/`goal` text or FK
  columns, `priority` (`critical|high|medium|low`) and a single `assignee` agent. Statuses: `backlog, todo,
  in_progress, in_review, done, blocked, cancelled`. Sentinel owns `in_review`, then `done` after merge. Add
  `created_by` and `origin_run_id` so subtasks created by agents are traceable, plus a `request_depth` cap
  against runaway delegation.
- **Atomic checkout.** When the daemon claims a task it sets `tasks.run_id` and `locked_at` in one `UPDATE ...
  WHERE status='todo'`, which prevents double dispatch.
- **Heartbeat fields in `agent.toml` `[heartbeat]`:** `enabled`, `interval_sec` or cron `schedule`,
  `wake_on_assignment` (default true), `timeout_sec` and `grace_sec`. The daemon coalesces wakeups while an agent
  is running, matching dot-deck's skip-if-running rule. `agents.last_heartbeat_at` is updated on every run.
- **The runs table mirrors `heartbeat_runs`:** `agent`, `task_id`, `invocation_source`
  (`timer|assignment|on_demand|automation`), `status` (`queued, running, succeeded, failed, cancelled,
  timed_out`), `started_at`, `finished_at`, `exit_code`, `error`, `session_id` (for resumable engines),
  `input_tokens`, `cached_input_tokens`, `output_tokens`, `cost_cents`, `model` and `engine`. Cost is stored per
  run, not in a separate `cost_events` table.
- **Budgets in `agent.toml` `[budget]`:** `monthly_cents` (0 = unlimited), `warn_percent` (default 80) and
  `hard_stop` (default true). The daemon sums `runs.cost_cents` for the current UTC month. At the warn level the
  dashboard shows a warning. At 100% it sets `agents.status='paused'` with `pause_reason='budget'` and stops
  dispatching to that agent until the next month or a manual resume.
- **Agent status values for the dashboard.** Combine their `idle, running, paused, error` with dot-deck's finer
  live states (thinking/working/waiting_input). Store `pause_reason` and `error_reason` next to `status`.
- **Engines are adapters.** Factory's `engines/` (claude, copilot, codex) play the role of `claude_local` and
  `codex_local`. A generic `process` engine is a cheap addition for Shell-style tasks.

## What we skip

- All governance gates: the `approvals` table, `pending_approval` hires, board sign-off and permission grants.
  Factory runs with full access by explicit choice.
- Multi-company tenancy, users and memberships, secrets/vault, channels (Slack/Discord/voice) and plugins.
- Separate `cost_events`, `budget_incidents` and reservations tables. Run-level cost is enough locally.
- Postgres. Factory stays on SQLite (`factory.db`).
- The managed instruction-bundle revisions and the YAML config editor. Factory edits `AGENT.md`/`agent.toml` on
  disk, versioned by git.
