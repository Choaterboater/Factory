# RESEARCH: `ai-history`, local read-only search over Claude Code transcripts

Scout, 2026-12-27.

## About the evidence

`research/` was basically empty. The 30-day collection returned one Hacker News item (a "Who wants to be hired" comment that has nothing to do with this topic), 0 from Stack Overflow, and 403 errors from Reddit, GitHub and Bluesky. X and Firecrawl were not configured. This is the seventh empty run caused by generic query wording ("ai history search own claude code"), not by the sources.

What I did instead:

1. **Measured the real target on this PC, read-only.** A Python scan of every `~/.claude/projects/**/*.jsonl` opened files in `rb` mode and wrote nothing. These numbers are the most reliable evidence in this document.
2. **Ran three targeted web searches** and read 7 competitor and blog pages. Two `claudeissues.com` pages would not resolve, so I cite them only from search snippets.

## 1. Measured facts about the target

Scans run 2026-12-27.

| Fact | Value | Why it matters |
|---|---|---|
| Files / size | **1,616 files, 2.67 GB**, 381,555 lines | Matches the job's 1,615 / 2.6 GB. |
| Full parse time (plain `json`, one thread) | **16 s** | A cold index costs about 16 s plus SQLite inserts. No need for Rust, threads or ripgrep. |
| Files changed in the last 24 h | **15 files, 8.9 MB** | Re-indexing by size and mtime cuts a warm run to roughly 1% of the work. |
| Record types | **35**, not 15 | `assistant` 124k, `user` 75k, `api-request` 51k, `attachment` 48k, `api-request-blob` 22k, `last-prompt`, `data-flow-records`, `atis-latch`, `queue-operation`, `custom-title`, `agent-name` … `failed` (3). The unknown-type counter has to be a real feature, not a fallback. |
| Broken JSON lines | **0** on disk today | The fixture still needs broken lines: a session being written right now can end on a partial last line. |
| `user` content shape | **71,323 list** vs **4,037 str** | See next row. |
| What's inside `user` lists | **71,146 `tool_result`**, 228 `text`, 10 `image` | **Nearly all "user" records are tool output, not things I asked.** Indexing every user record would flood "what did I ask" with Bash output. |
| Real prompt text | 4,038 str prompts plus 228 text blocks. Only **1,910** are non-sidechain (main-session) str prompts | The "what did I ask" corpus is small. |
| Prompt length | median 1.0 KB, p99 66 KB, **max 518 KB** | Pipeline prompts paste whole documents, so snippets must be cut to a fixed length. |
| `assistant` blocks | 71,166 `tool_use`, 44,831 `thinking`, **7,945 `text`** | Index only `text`. smc's README says thinking is redacted to a signature, so it is worthless for search. |
| Indexable text | **35 MB total** (out of 2.67 GB) | The FTS DB will be tens of MB. |
| Subagent files | **1,105 of 1,616** files. 55,381 of 75,374 user records have `isSidechain: true` | Subagents dominate. The default view has to be the main session; subagents are opt-in and roll up to their parent. |
| Folder depth below `projects/` | 1 → 511 files, 3 → 171, 5 → 935 | A recursive glob is required. `projects/<slug>/<uuid>.jsonl` is not the only layout. |
| Files with more than one `sessionId` | 3 | Session ≠ file. Key sessions by `sessionId`, and track files separately for re-indexing. |
| Session titles | `custom-title` (4,650, key `customTitle`) and `ai-title` (356, key `aiTitle`) | A timeline can show titles, not just UUIDs. |
| "Files changed" source | `tool_use` `Edit`/`Write` `input.file_path`: **6,995** calls. `toolUseResult.filePath`: only ~2,000 | Use `tool_use` inputs. Edits made through `Bash` (46k calls) **cannot** be attributed; say so in the output. |
| `entrypoint` on user records | `claude-desktop` 66,112, `sdk-cli` 9,137, `sdk-ts` 98, `cli` 27 | On this PC the factory pipeline (`sdk-cli`) writes many "user" prompts. Filtering by entrypoint separates human questions from robot jobs. |
| Oldest record | 2026-05-03 | This machine keeps more than 30 days already (see pain point P2). |

Every `user`/`assistant` record has these keys: `parentUuid, isSidechain, type, message, uuid, timestamp, userType, entrypoint, cwd, sessionId, version, gitBranch`. Treat everything else as optional. There are 194 distinct `cwd` values.

## 2. Who wants this and why

- **Heavy Claude Code users with hundreds to thousands of sessions.** One author had "1,063 Claude Code conversations and couldn't find anything" (940 of them subagent files) and built claude-grep ([dev.to/coolcorexix](https://dev.to/coolcorexix/i-had-1063-claude-code-conversations-and-couldnt-find-anything-so-i-built-claude-grep-45k2)). Simon Willison keeps 379 MB of logs ([simonwillison.net](https://simonwillison.net/2025/Oct/22/claude-code-logs/)).
- **People recovering context after compaction or a new session.** smc exists because after compaction the history "is gone" from context ([smc README](https://docs.rs/crate/smc-cli-cc/latest/source/README.md)).
- **Us (internal).** This machine has 2.67 GB across 194 working folders, written by both a human (desktop) and the factory pipeline (sdk-cli). "What did I ask an AI to do about X" and "what did build N touch" are real questions here today.

## 3. Top pain points and feature requests

| # | Pain point / request | Source |
|---|---|---|
| P1 | `/resume` search **matches only session title or first prompt**, not content. Several requests ask for full-text search. | [claude-grep post](https://dev.to/coolcorexix/i-had-1063-claude-code-conversations-and-couldnt-find-anything-so-i-built-claude-grep-45k2); issues #36710 and #30744 (claudeissues.com mirror, search snippet only); [4-tools comparison](https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie) ("No search. You're scrolling through session titles…") |
| P2 | **Transcripts are silently deleted after 30 days** (`cleanupPeriodDays`), and there is no undelete. A separate index that keeps rows after the source file is gone is the main reason people want one. | [Simon Willison](https://simonwillison.net/2025/Oct/22/claude-code-logs/), [llmnesia blog](https://www.llmnesia.com/blog/claude-code-deletes-sessions-after-30-days), [anthropics/claude-code#51779](https://github.com/anthropics/claude-code/issues/51779), [#62272](https://github.com/anthropics/claude-code/issues/62272) |
| P3 | `--resume` shows **only the current folder's sessions**. Users ask for an "all directories" option and can't remember which hashed `projects/` folder a session was in. | issue #13802 (claudeissues.com mirror, search snippet only); commenter on the [4-tools comparison](https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie) |
| P4 | **Raw JSONL is mostly tool output**, "poor for actually finding something". This matches our measurement: 71k of 75k user records are `tool_result`. | [llmnesia blog](https://www.llmnesia.com/blog/claude-code-deletes-sessions-after-30-days); section 1 |
| P5 | **Subagent transcripts swamp results** and can't be resumed on their own, so they need mapping to the parent session. | [claude-grep post](https://dev.to/coolcorexix/i-had-1063-claude-code-conversations-and-couldnt-find-anything-so-i-built-claude-grep-45k2); section 1 (1,105 of 1,616 files) |
| P6 | The built-in `sessions-index.json` gets **corrupted** and sessions "vanish from the list" while the JSONL files are fine. Users want a tool that derives everything from the JSONL. | [4-tools comparison](https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie) |
| P7 | People want **"which session touched file X"** and a code-change view. | clio `--touched`/`file-history`, smc `--file` ([clio](https://github.com/linhn0617/clio), [smc](https://docs.rs/crate/smc-cli-cc/latest/source/README.md)); claude-history criticised for having no diff view ([4-tools comparison](https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie)) |
| P8 | **The tool finds its own output.** A search run inside Claude Code lands in the live transcript and comes back as a hit. | smc `--exclude-live`; cc-conversation-search filters "conversations about searching" ([cc-conversation-search](https://github.com/akatz-ai/cc-conversation-search)) |

## 4. Existing tools

The space is crowded. There is **no gap for another public tool**: clio already ships nearly this exact design. We build `ai-history` because it is internal, dependency-free, read-only by guarantee, and fitted to the 35 record types and pipeline-heavy prompts on this machine. We are not building it to compete.

| Tool | How it works | Strengths | Weaknesses |
|---|---|---|---|
| **Built-in** `--resume` / `/resume` | Session picker | Resume in one keystroke | Title-only search (P1); current folder only (P3); index corruption (P6) |
| **clio** (Go, MIT) ([repo](https://github.com/linhn0617/clio)) | SQLite FTS5, trigram tokenizer, BM25 + recency. Incremental catch-up on each command; file watcher under MCP | Closest competitor. Has `--since`, `--touched`, `file-history`, `activity`, subagents opt-in, tool output excluded by default, secret masking, keeps rows after deletion, MCP + TUI | Go binary to install. Change-detection rule not documented. A large surface (MCP, hooks, Codex sources) |
| **smc** (Rust, MIT) ([README](https://docs.rs/crate/smc-cli-cc/latest/source/README.md)) | No index; parallel brute-force scan, BM25 at query time | `--file`, `--branch`, `--tool` filters; JSONL output with a token budget; `--exclude-live` | Rescans everything on every query; nothing left once Claude Code deletes the files; needs a Rust toolchain |
| **cc-conversation-search** (Python, MIT, experimental) ([repo](https://github.com/akatz-ai/cc-conversation-search)) | SQLite FTS5, "JIT" index before every search | `--project`, date filters, `context`, `tree`, prints the `resume` command | **Truncates assistant text** to the first 500 and last 200 chars, so matches deep in a reply are missed. `init` defaults to 7 days. No files-changed view |
| **claude-grep / ccfind** (Python + rg + fzf, MIT) ([post](https://dev.to/coolcorexix/i-had-1063-claude-code-conversations-and-couldnt-find-anything-so-i-built-claude-grep-45k2)) | No index; ripgrep, then a Python parser, then fzf | Live search; maps subagents to parent; Enter resumes | Needs rg and fzf; no project/date filter, no timeline; nothing left after deletion |
| **claude-history** (Rust TUI) ([docs.rs](https://docs.rs/claude-history)) | Fuzzy search TUI | Fast, has a resume/fork flow | Fuzzy only; no diff/files view ([comparison](https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie)) |
| **CCHV, Mantra, LLMnesia** | Electron viewer / desktop replay / browser extension | Analytics, replay, cross-vendor | Not terminal-native; CCHV has no content search; LLMnesia is a paid vault |
| **mcncarl/Reed** (the job's inspiration) | — | — | License NOASSERTION and non-commercial: **idea only, no code**, as the job says |

## 5. Recommendations: what we must build to be worth using

1. **Index the human's words, not the tool traffic.**
   - Index `user` records only when content is a `str` or has `text` blocks. Skip `tool_result` and `image`. That drops 71k of 75k user records.
   - Index `assistant` `text` blocks only. Skip `thinking` and `tool_use`.
   - Store `role`, `isSidechain` and `entrypoint` as filter columns. `ask "X"` should default to non-sidechain user prompts, with `--entrypoint` and `--include-subagents` to widen it.
   - Never truncate before indexing (cc-conversation-search's flaw). Do cut **snippets** to about 300 chars, because prompts go up to 518 KB.
2. **Re-index incrementally, and keep rows when a file disappears.**
   - A `files(path, size, mtime_ns, sessions…)` table. Re-parse a file only when `(size, mtime_ns)` changed, and delete then reinsert that file's rows inside one transaction.
   - When a source file is gone, **mark it `missing` and keep its rows.** That is the answer to the 30-day deletion (P2), and it never touches the source.
   - Target on this PC: cold about 16 s parse plus inserts, warm (15 files a day) under 1 s.
   - Report `indexed / skipped-unchanged / missing / unknown-type counts / bad lines` after every run.
3. **Make the read-only guarantee real and tested.**
   - The DB lives outside `~/.claude` (e.g. `%LOCALAPPDATA%`/`$XDG_DATA_HOME/ai-history/index.db`, overridable). Refuse to run if `--db` resolves inside the transcript root.
   - Open transcripts with `open(path, "rb")` only.
   - In the test, snapshot `(size, mtime_ns, sha256)` of every fixture file before and after `index`, and assert they are identical.
   - Do not use `sqlite3` `ATTACH` or watchers on the transcript folder.
4. **Tolerate records instead of trusting a schema.**
   - Recursive glob (depths 1, 3 and 5 all exist).
   - Key sessions by `sessionId`, not filename, since 3 files hold more than one session.
   - Count unknown `type`s. Count non-JSON or non-dict lines as `bad_lines` and continue.
   - A partial last line is normal for a live session.
   - The fixture needs: str and list user content, a `tool_result`-only user record, a `thinking` block, an unknown type, a truncated last line, a non-dict JSON line, a subagent file at `<uuid>/subagents/agent-*.jsonl`, and a file holding two `sessionId`s.
5. **Timeline and files-changed views from data that actually exists.**
   - `timeline <project>`: group by `cwd` (194 on this PC), so users don't need the hashed folder name (P3). One line per session: start/end timestamp, title from `custom-title`/`ai-title` (else the first prompt, cut short), `gitBranch`, prompt count.
   - `files <session>`: `Edit`/`Write`/`NotebookEdit` `input.file_path` from `tool_use` (6,995 calls; `toolUseResult.filePath` covers fewer than a third). Print a fixed note that edits made via `Bash` aren't tracked.
6. **Small, scriptable output.**
   - `--json` on every command.
   - Print `cd <cwd> && claude --resume <sessionId>` for each hit, the one feature every competitor has.
   - `--exclude-session <id>` (or an env var) so a search run inside Claude Code doesn't match itself (P8).
   - Stdlib only: `sqlite3` with FTS5 (check `PRAGMA compile_options` and fail with a clear message if FTS5 is missing), `argparse`, `json`. Use the `unicode61` tokenizer by default. Trigram, as clio uses, is an option if code and identifier search is poor.

## 6. Notes for the plan/build step (scaffold mismatch)

- The job says **CLI** at `projects/internal/ai-history`. The pipeline scaffolded **`api-fastapi`** at `projects/internal/ai-history-search-your/`, and CI (`.github/workflows/internal-ai-history-search-your.yml`) filters on **that** path.
  - Recommendation: build in this folder so CI runs on it.
  - Replace the FastAPI `ItemStore` demo with a package exposing a `[project.scripts] ai-history = …` entry point, and drop `fastapi`/`uvicorn` from the runtime deps.
  - Keep `ruff` and `pytest` in the dev extra so the CI commands still pass.
  - Update `AGENTS.md`/`README.md`, which currently describe a REST API. If the folder name must become `ai-history`, the workflow path filter must move with it.
- `gh auth status` fails (invalid token), so shipping a PR will fail with 401 until `gh auth login -h github.com` is run.
- The tests must not read the real `~/.claude`. Point the root at a fixture folder through `--root` or an env var.

## Sources

- https://dev.to/coolcorexix/i-had-1063-claude-code-conversations-and-couldnt-find-anything-so-i-built-claude-grep-45k2
- https://dev.to/gonewx/i-tested-4-tools-for-browsing-claude-code-session-history-17ie
- https://github.com/linhn0617/clio
- https://github.com/akatz-ai/cc-conversation-search
- https://docs.rs/crate/smc-cli-cc/latest/source/README.md
- https://docs.rs/claude-history
- https://simonwillison.net/2025/Oct/22/claude-code-logs/
- https://www.llmnesia.com/blog/claude-code-deletes-sessions-after-30-days
- https://github.com/anthropics/claude-code/issues/51779
- https://github.com/anthropics/claude-code/issues/62272
- claudeissues.com mirrors of issues #36710, #30744, #13802, #43797 (search snippets only; domain did not resolve)
- Local measurement: read-only Python scan of `~/.claude/projects` on this PC, 2026-12-27
