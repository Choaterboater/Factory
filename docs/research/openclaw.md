# Research: openclaw/openclaw

Repo: https://github.com/openclaw/openclaw (default branch `main`, TypeScript).

OpenClaw is a self-hosted personal-agent "Gateway". Each agent has a
workspace directory of plain Markdown files: persona, operating rules, user
notes, daily memory, curated long-term memory and skills. These files are
injected into the prompt at session start. Memory exists only as files on
disk. Background jobs distill daily notes into `MEMORY.md` ("dreaming"),
flush memory before context compaction, and turn repeated procedures into
learned skills ("self-learning"). Config and run state live in
`~/.openclaw/`, outside the workspace. The older `HEARTBEAT.md` mechanism has
been retired in favour of ordinary scheduled automation jobs.

## Key mechanisms

- **Workspace layout** (`docs/concepts/agent-workspace.md`):
  - Location: default `~/.openclaw/workspace`; per agent `agents.entries.<id>.workspace` or `<root>/<agentId>`.
  - Files:
    - `AGENTS.md`: operating instructions, loaded every session
    - `SOUL.md`: persona/tone
    - `USER.md`: facts and directives about the user, 4000-char cap
    - `IDENTITY.md`: `- Label: value` lines for Name/Theme/Emoji/Avatar/Creature/Vibe
    - `BOOT.md`: startup checklist
    - `BOOTSTRAP.md`: first-run ritual, deleted afterwards
    - `memory/YYYY-MM-DD.md`: daily log
    - `MEMORY.md`: curated long-term memory
    - `DREAMS.md`
    - `skills/`
  - Injection budget: `bootstrapMaxChars` 20000 per file and `bootstrapTotalMaxChars` 60000 total. Oversized files
    are truncated in context but left intact on disk.
  - Config is in `~/.openclaw/openclaw.json` and per-agent state in
    `~/.openclaw/agents/<id>/agent/openclaw-agent.sqlite`. The docs recommend a private git repo for the workspace.
- **Persona** (`docs/reference/templates/SOUL.md`): a short bullet list of values, a `## Vibe` section, and the
  closing line "This file is yours to evolve. If you change it, tell the user."
  Role templates (`docs/reference/templates/roles/reviewer/CLAW.md`) use YAML frontmatter
  `schemaVersion`, `agent.{id,name,description,identity.{name,emoji,theme}}` and
  `workspace.bootstrapFiles.<file>.source`, with a body "soul" paragraph.
  `presets/team.json` declares `coordinator` plus `specialists[]` (researcher, writer, reviewer).
- **Memory writes** (`docs/concepts/memory.md`, `docs/concepts/compaction.md`,
  `src/auto-reply/reply/memory-flush-plan.ts`, `src/agents/memory-flush-content.ts`):
  - Daily notes are indexed for `memory_search`/`memory_get`.
  - Before compaction, a silent "memory flush" turn writes durable notes. Config:
    - `agents.defaults.compaction.memoryFlush.enabled` (default true)
    - `softThresholdTokens` (default 4000 tokens before the compaction threshold)
    - `forceFlushTranscriptBytes` (default `2mb`)
  - The flush is append-only. `assertNewMemoryFlushContent` rejects any paragraph already present in the note, so
    the model must append only new facts. A failed flush never discards history.
- **Dreaming** (`docs/concepts/dreaming.md`): a cron-driven sweep with phases light, REM, deep.
  - Light and REM stage and reflect, and never write `MEMORY.md`.
  - Deep ranks candidates with gates `minScore`, `minRecallCount` and `minUniqueQueries`. A tool-free completion
    returns add/merge/supersede decisions, not replacement prose.
  - The writer keeps prior entries within `maxPriorEntryLossFraction`, requires a `Source: path#Lx-Ly` reference
    per promoted entry, and stays within the bootstrap char budget.
  - Promoted entries carry `<!-- trigger: ... -->` and `<!-- importance: 1-10 -->` comments.
  - The previous `MEMORY.md` is snapshotted to SQLite before each rewrite, and a diary entry goes to `DREAMS.md`.
  - Cron, heartbeat and subagent sessions are excluded from ingestion.
- **Skills** (`src/skills/loading/frontmatter.ts`, `src/skills/types.ts`, `docs/tools/skills.md`,
  `skills/skill-creator/SKILL.md`). The format follows the AgentSkills spec:
  - Required frontmatter: `name`, `description`.
  - Optional: `homepage`, `license`, `allowed-tools`, `user-invocable` (default true),
    `disable-model-invocation` (default false), `command-dispatch: tool`, `command-tool`, `command-arg-mode: raw`.
  - Gating block `metadata.openclaw` (JSON5): `always`, `emoji`, `homepage`, `skillKey`, `primaryEnv`, `os[]`,
    `requires.{bins,anyBins,env,config}` and `install[]` (kind `brew|node|go|uv|download`).
  - The body may use `{baseDir}`. Layout: `references/`, `scripts/`, `assets/`.
  - Precedence, highest first:
    1. `<workspace>/skills`
    2. `<workspace>/.agents/skills`
    3. `~/.agents/skills`
    4. `<state>/skills`
    5. `<state>/agents/<id>/agent/workshop-skills`
    6. bundled
    7. `skills.load.extraDirs`
- **Self-learning** (`docs/tools/self-learning.md`). After every 10 model iterations in a session, a background
  review forks the conversation and saves or patches "learned skills" through `skill_workshop`. The default mode is
  `auto`; `propose` creates drafts instead. Unused learned skills are archived after 30 days, and a daily "skill
  diet" shrinks oversized skills.
- **Heartbeat to cron** (`docs/gateway/heartbeat.md`, `docs/automation/cron-jobs.md`):
  - `HEARTBEAT.md` and `agents.*.heartbeat` are retired. `openclaw doctor --fix` converts them to automation jobs.
  - Default "Proactive check" job: every 30 minutes, disabled by default.
  - Policies: `activeHours`, `idleOnly`, `payload.skipIfScratchEmpty`. Each job has revision-guarded "scratch"
    text.
  - A run with nothing to report returns `NO_REPLY`. `record_result` with `no_change` suppresses delivery.
- **Local operation**: the repo has provider docs `docs/providers/ollama.md` and `docs/providers/lmstudio.md`
  (seen in the tree, not read in detail). All memory and skills are local files plus local SQLite.

## What Factory v2 adopts and how

- **Split persona from rules.** `AGENT.md` holds the job/operating rules (AGENTS.md role) and a short `## Persona`
  section (SOUL.md role). Identity fields (display name, emoji/icon, theme) go in `agent.toml` under `[identity]`
  next to `icon.svg`.
- **Two-tier memory.** Each run appends to `agents/<name>/memory/YYYY-MM-DD.md` (raw reflection, append-only,
  dedupe paragraphs before appending). The learning loop compresses this into `MEMORY.md`:
  - entries carry `Source: memory/<date>.md` and an `importance` 1-10 tag
  - the previous `MEMORY.md` is kept in a `runs`-linked snapshot (or `memory/.history/`) before each rewrite
  - a fixed char cap (about 20000) per file, so injection stays bounded
- **Injection budget.** The engine prompt builder injects AGENT.md, then MEMORY.md, then the skill index, each
  truncated to a per-file char cap with a total cap. The files on disk are never truncated.
- **SKILL.md frontmatter.** Required `name` and `description`. Optional `user-invocable`,
  `disable-model-invocation`, `allowed-tools`, `license`, and `metadata.factory` with `requires.bins`/`requires.env`
  for gating, plus Factory extras (`origin: learned|authored`, `uses`, `last_used`).
  - Precedence: `agents/<name>/skills/` beats the shared `skills/` directory.
  - Only `name` and `description` go into the prompt index. The engine reads the full SKILL.md on demand.
- **Skill promotion.** The post-run reflection may propose a skill after hard multi-step work. Skills not used in 30
  days get archived. Usage counts come from the `runs` table for scorecards.
- **Heartbeats are cron jobs.** The agent.toml `schedule` (cron) plus a `heartbeat_prompt` creates a recurring
  task in the layer C daemon, with `active_hours` and `idle_only` options. A run that returns `NO_REPLY` is logged
  in `runs` with outcome `no_change` and does not notify.
- **Exclude scheduled and no-change runs from memory distillation**, as dreaming does, so heartbeat noise does
  not pollute MEMORY.md.

## What we skip

- Chat channels and delivery (Discord, Telegram, owner DM routing) and the Gateway server/Control UI.
- Sandbox, approval and allowlist machinery, and skill install specs (`install[]`). Factory runs with full access.
- The SQLite recall store with multi-phase scoring (light/REM/deep thresholds). We use one LLM compaction pass
  with source references and a loss cap.
- ClawHub/skill library sync, personal skill libraries and `skill_workshop` proposal drafts.
- `USER.md`/`BOOTSTRAP.md` onboarding rituals. Factory has one operator and seeds agents from templates.
