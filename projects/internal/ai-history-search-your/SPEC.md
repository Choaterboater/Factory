# SPEC: `ai-history`, local read-only search over Claude Code transcripts

Atlas, 2026-12-27. Based on RESEARCH.md (Scout, same day). There is no REVERSE.md.

## Scaffold mismatch (read first)

The job asks for a **CLI**. The pipeline scaffolded the **`api-fastapi`** template. CI
(`.github/workflows/internal-ai-history-search-your.yml`) is path-filtered on
**this** folder, so build here and keep the folder name and the package name
`ai_history_search_your`. The job's `projects/internal/ai-history` path is not used.

| Template file | Action |
|---|---|
| `src/ai_history_search_your/main.py`, `models.py`, `store.py` | **Delete** |
| `tests/test_api.py` | **Delete** |
| `pyproject.toml` | Remove `fastapi`/`uvicorn` from `dependencies` (it becomes `[]`), remove `httpx` from `dev`, add `[project.scripts] ai-history = "ai_history_search_your.cli:main"`, fix `description` |
| `README.md`, `AGENTS.md` | Rewrite for a CLI (commands, flags, env vars, read-only guarantee) |
| `.factory/project.json` | Change `commands.run` to `python -m ai_history_search_your --help`; fix `description` |
| `.gitattributes` | Already added by Atlas (`tests/fixtures/** -text`). Keep it |
| `tests/fixtures/projects/**` | Already added by Atlas. **Commit as is, do not regenerate or edit** (hashes below) |

## What it is

`ai-history` is a stdlib-only Python command-line tool that builds an SQLite FTS5 index of
your own Claude Code transcripts (`~/.claude/projects/**/*.jsonl`) and answers three
questions: "what did I ask an AI to do about X" (`ask`), "what sessions happened in this
project" (`timeline`), and "what files did this session change" (`files`). It indexes
only the human's prompts and the assistant's visible text, not tool output or thinking.
It re-parses only files whose size or mtime changed, keeps rows for transcripts that
Claude Code has since deleted (its 30-day cleanup), and never writes to the transcript
folder. It is for the factory's own user on this PC, who has 1,616 transcript files
(2.67 GB) written by both a human (desktop) and the factory pipeline (`sdk-cli`). The
idea comes from mcncarl/Reed (licence NOASSERTION, non-commercial): idea only, no code.

## Language, framework, how it is run

- Python ≥ 3.11, **stdlib only at runtime**: `sqlite3` (FTS5, `unicode61` tokenizer), `argparse`, `json`, `pathlib`.
- Dev tools: `pytest`, `ruff` (dev extra).
- Install: `python -m pip install -e ".[dev]"`
- Lint/build: `python -m ruff check . && python -m compileall -q src`
- Test: `python -m pytest -q`
- Run: `ai-history <command> ...` or `python -m ai_history_search_your <command> ...`

Suggested modules (builder may adjust): `paths.py` (root/DB resolution, guard),
`parse.py` (pure: bytes line → extracted items, no I/O), `indexer.py` (files table,
incremental run), `query.py` (ask/timeline/files SQL), `cli.py` (argparse, output),
`__main__.py`.

### Settings

| Setting | Flag | Env var | Default |
|---|---|---|---|
| Transcript root | `--root PATH` | `AI_HISTORY_ROOT` | `~/.claude/projects` |
| Index DB | `--db PATH` | `AI_HISTORY_DB` | Windows (`os.name == "nt"`): `%LOCALAPPDATA%\ai-history\index.db`; else `$XDG_DATA_HOME/ai-history/index.db`, falling back to `~/.local/share/ai-history/index.db` |
| Sessions to hide from `ask` | `--exclude-session ID` (repeatable) | `AI_HISTORY_EXCLUDE_SESSION` (comma-separated) | none |

Flags beat env vars. Every subcommand accepts `--db` and `--json`; `index` also accepts `--root`.

### Parsing rules (apply exactly)

1. Find files with a recursive glob `**/*.jsonl` under the root (depths 1, 3 and 5 all occur).
2. Open each file with `open(path, "rb")` only. Iterate lines; skip lines that are empty after `strip()`.
3. `json.loads(line)` raising `ValueError` (this includes `UnicodeDecodeError`) → `bad_lines += 1`. A parsed value that is not a `dict` → `bad_lines += 1`. A truncated last line is just a bad line.
4. `type == "user"`: counted in `records.user`. Text = `message.content` if it is a `str`; if a `list`, the `text` of every `{"type":"text"}` block joined with `"\n"`. `tool_result` and `image` blocks are ignored. If the text is empty after `strip()`, no message row (the record still counts).
5. `type == "assistant"`: counted in `records.assistant`. Text = `text` blocks joined with `"\n"`; `thinking` and `tool_use` never go into text. For each `tool_use` block: name `Edit`/`Write` → an edit with `input.file_path`; `NotebookEdit` → an edit with `input.notebook_path`; `Bash` → `bash_calls += 1` for the session.
6. `type == "custom-title"` (key `customTitle`) and `"ai-title"` (key `aiTitle`): counted in `records`, stored as titles for their `sessionId`. The **last one in file order** wins within each kind.
7. Any other `type` (or a missing/non-string type, counted as `"<none>"`) → `other_types[type] += 1`. Never an error.
8. Message rows keep: `session_id` (`sessionId`, never the filename: one file can hold two sessions), `role`, `timestamp`, `cwd`, `git_branch`, `entrypoint`, `is_sidechain`, full text (**never truncated before indexing**), and the file they came from.

### Index rules

- A `files` table stores `path` (relative to root, `/` separators), `size`, `mtime_ns`, `status` (`ok`/`missing`).
- A file is re-parsed when it is new or its `(size, mtime_ns)` differs from the stored pair. Re-parsing deletes that file's message/edit/title/bash rows and inserts the new ones **in one transaction**.
- A file in the DB that is no longer on disk gets `status = 'missing'`; **its rows are kept and still searchable**. If it reappears it is re-parsed and set back to `ok`.
- `index` refuses to run (exit 2, message containing `inside`, nothing created) when the resolved `--db` path is inside the resolved root.
- On connect, check FTS5 is available; if not, exit 1 with `SQLite FTS5 is not available`.

### Output shapes (`--json`; stdout holds exactly one JSON document and nothing else)

`index`:
```json
{"files_seen": 4, "indexed": 4, "unchanged": 0, "missing": 0,
 "records": {"user": 7, "assistant": 6, "custom-title": 3, "ai-title": 1},
 "messages_indexed": 11, "other_types": {"api-request": 1, "attachment": 1, "cost-state": 1, "frobnicate-v9": 1},
 "bad_lines": 4, "db_messages": 11}
```
`records`, `messages_indexed`, `other_types` and `bad_lines` cover only the files parsed in this run (`records` keys with 0 may be omitted; `other_types` is `{}` when nothing was parsed). `db_messages` is the total message rows in the DB after the run.

`ask` → a JSON list of hits, each:
`{"session_id", "role", "timestamp", "cwd", "git_branch", "entrypoint", "is_sidechain", "source_missing", "snippet", "resume"}`
where `snippet` is FTS5 `snippet()` with `[`/`]` around matches and `…` as ellipsis, then cut to at most 300 characters, and `resume` is `cd "<cwd>" && claude --resume <session_id>`. Order: bm25 rank, then newest timestamp. Default `--limit 20`.

`timeline` → a JSON list of sessions, sorted by `start` ascending, each:
`{"session_id", "cwd", "start", "end", "title", "git_branch", "prompts", "subagent_messages"}`
over the session's message rows: `start`/`end` = min/max timestamp of non-sidechain rows; `cwd` and `git_branch` from the latest non-sidechain row; `prompts` = non-sidechain user rows; `subagent_messages` = sidechain rows. `title` = custom-title, else ai-title, else the first non-sidechain user prompt with whitespace collapsed, cut to 60 characters (if longer: first 59 characters + `…`).

`files` →
`{"session_id", "files": [{"path", "tools", "count", "first_seen"}], "bash_calls", "note": "Edits made through Bash are not tracked."}`
`files` sorted by `first_seen` ascending; `tools` is the sorted unique tool names; sidechain (subagent) edits are included.

### Commands and flags

- `ai-history index [--root R] [--db D] [--json]`
- `ai-history ask QUERY [--role user|assistant|all] [--include-subagents] [--entrypoint E] [--project SUBSTR] [--since YYYY-MM-DD] [--exclude-session ID]... [--limit N] [--raw] [--db D] [--json]`
  - Defaults: `--role user`, sidechain rows excluded.
  - `--project` = case-insensitive substring of `cwd`. `--since` = timestamp ≥ that date (UTC).
  - Without `--raw`, the query is split on whitespace and each token is wrapped as an FTS5 phrase with `"` doubled, so the tokens are ANDed and no user input causes an FTS syntax error. `--raw` passes the query to `MATCH` unchanged; an FTS syntax error then exits 2 with a one-line message on stderr, no traceback.
- `ai-history timeline [PROJECT] [--db D] [--json]` — PROJECT is a case-insensitive substring of a session's non-sidechain `cwd`; omitted = all sessions.
- `ai-history files SESSION [--db D] [--json]` — SESSION is a full id or a unique prefix.
- Exit codes: 0 success (including zero hits); 1 = DB missing (`run 'ai-history index' first`, and the DB file is **not** created), session not found, ambiguous prefix (stderr lists the matches), FTS5 missing; 2 = usage error, DB inside root, FTS syntax error with `--raw`.
- Human (non-`--json`) output: `ask` prints, per hit, a header line (timestamp, first 8 chars of session id, cwd), the snippet, and the `resume` line. `timeline` prints one line per session. `files` prints one path per line and then the Bash note. Exact human layout is the builder's choice.

## Features

1. **Incremental read-only indexer** (`index`): recursive glob, size+mtime change detection, missing-file retention, per-run counters including unknown types and bad lines.
2. **"What did I ask" search** (`ask`): FTS5 over prompts by default, with role/subagent/entrypoint/project/date/exclude filters, safe query quoting, short snippets and a resume command.
3. **Project timeline** (`timeline`): sessions grouped by `cwd` substring with titles, branch and prompt counts.
4. **Files a session changed** (`files`): from `Edit`/`Write`/`NotebookEdit` tool calls, with a count of untracked Bash calls.
5. **Safety and scripting**: DB outside the transcript root (enforced), `rb`-only reads, `--json` on every command, env-var configuration.

## Fixture (committed by Atlas; do not edit)

Root `tests/fixtures/projects/`. Session ids: S1 `11111111-1111-4111-8111-111111111111`,
S2 `22222222-2222-4222-8222-222222222222`, S3 `33333333-3333-4333-8333-333333333333`,
S4 `44444444-4444-4444-8444-444444444444`.

| File | Bytes | sha256 | Contents |
|---|---|---|---|
| `C--proj-beta/22222222-2222-4222-8222-222222222222.jsonl` | 1930 | `0734547debdc6173b5bbf55f41415cdaff3ef9225a5d4a976b2cee5edaec59e0` | S2 (`sdk-cli`, branch `feat/haiku`, ai-title "Beta haiku") and S3 (no title) in one file; ends in a truncated line with no newline |
| `D--work-alpha/11111111-1111-4111-8111-111111111111.jsonl` | 3878 | `fe96ebd46276e18c594a7c993509e0b1f638b77310359e9ad94083af2863dcf0` | S1, custom-title "Alpha refactor"; str and list user content; `tool_result`-only user ("mongoose"); `thinking` ("quokka"); Edit/Write/Bash/NotebookEdit; `api-request`, `attachment`, `frobnicate-v9`; non-JSON, `[1, 2, 3]`, invalid-UTF-8 lines |
| `D--work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-a1b2c3.jsonl` | 976 | `da2907f889c4c4bf567dc5d5f4c73539af00c7b60055086b4034f885ea7d3f5b` | S1 sidechain: prompt and reply about "zebra", Edit `helpers.py` |
| `E--deep/x/y/z/44444444-4444-4444-8444-444444444444.jsonl` | 2838 | `de0b82d19639027e1f412b3038f55b65c5f60f127126150048f545043b892df6` | S4 at depth 5; a 2,198-char prompt with "pangolin" at the very end; `cost-state`; two custom-titles ("Old deep title" then "Deep dive") |

Tests must **copy** the fixture to `tmp_path` (`shutil.copytree`, which keeps mtimes) and
point `--root` at the copy, and must never read the real `~/.claude`. Tests that mutate
files (append, touch, delete) work on that copy only.

## Acceptance criteria

All run with `python -m pytest -q` unless stated. "Fresh index" = `ai-history index --root <copy> --db <tmp>/index.db --json` on an untouched fixture copy. Session-id sets are compared as sets unless an order is stated.

**Project shape**
1. `src/ai_history_search_your/main.py`, `models.py`, `store.py` and `tests/test_api.py` do not exist; `pyproject.toml` `[project].dependencies` is empty and contains no `fastapi`/`uvicorn`; `[project.scripts]` has `ai-history = "ai_history_search_your.cli:main"`.
2. `python -m ruff check .` exits 0; `python -m compileall -q src` exits 0; `python -m pytest -q` exits 0.
3. After install, `ai-history --help` and `python -m ai_history_search_your --help` both exit 0 and list `index`, `ask`, `timeline`, `files`.
4. `git diff` shows the four fixture files unchanged and their sha256 values equal the table above (a test asserts the hashes).

**Indexer**
5. Fresh index outputs exactly the `index` JSON shown under "Output shapes" (`files_seen` 4, `indexed` 4, `unchanged` 0, `missing` 0, `records` user 7 / assistant 6 / custom-title 3 / ai-title 1, `messages_indexed` 11, `other_types` {api-request 1, attachment 1, cost-state 1, frobnicate-v9 1}, `bad_lines` 4, `db_messages` 11), exit 0.
6. Running index a second time with no changes gives `indexed` 0, `unchanged` 4, `missing` 0, `messages_indexed` 0, `bad_lines` 0, `other_types` {}, `db_messages` 11.
7. Appending one valid S4 user line (text `ocelot sighting`, ending in `\n`) to the S4 file, then indexing: `indexed` 1, `unchanged` 3, `db_messages` 12; `ask ocelot --json` returns exactly 1 hit with `session_id` S4.
8. Changing only the S1 main file's mtime (`os.utime`, +10 s, same bytes), then indexing: `indexed` 1, `unchanged` 3, `db_messages` 11 (no duplicate rows; `ask "yak shaver" --json` still returns exactly 1 hit).
9. Deleting the S2/S3 file from the copy, then indexing: `files_seen` 3, `missing` 1, `db_messages` 11; `ask walrus --json` returns 1 hit for S3 with `source_missing` true. Restoring the file (same bytes) and indexing again: `missing` 0, `indexed` 1, and that hit's `source_missing` is false.
10. **Read-only:** before and after running `index`, `ask zebra`, `timeline`, and `files 11111111` against the copy, a snapshot of every path under the root (`rglob("*")`: relative path, and for files `size`, `mtime_ns`, sha256) is identical: no file changed and no file or folder was added.
11. `index --root <copy> --db <copy>/index.db` and `--db <copy>/C--proj-beta/x.db` each exit 2, stderr contains `inside`, and neither DB file exists afterwards.
12. `ask zebra --db <tmp>/nope.db` (DB never created) exits 1, stderr contains `ai-history index`, and `<tmp>/nope.db` does not exist afterwards.
13. A unit test of the FTS5 check, given a connection stub whose FTS5 `CREATE VIRTUAL TABLE` raises `sqlite3.OperationalError`, gets an error whose message contains `SQLite FTS5 is not available`.
14. Synthetic scale: a test generates 200 files × 250 valid user/assistant lines in `tmp_path`; the cold index reports `indexed` 200; the warm second run reports `unchanged` 200 and finishes in under 3 s wall time.

**ask**
15. After a fresh index, `ask zebra --json` returns sessions {S1, S2} (2 hits, all `role` "user", all `is_sidechain` false).
16. `ask zebra --include-subagents --json` → 3 hits ({S1 ×2, S2}); `ask zebra --role all --json` → 3 hits; `ask zebra --role all --include-subagents --json` → 5 hits.
17. Text that must not be indexed is not found: `ask quokka --role all --include-subagents --json` (thinking), `ask mongoose --role all --include-subagents --json` (tool_result) and `ask frobnicate --role all --include-subagents --json` (unknown type) each return `[]` with exit 0.
18. Filters: `ask zebra --entrypoint sdk-cli` → {S2}; `ask zebra --project ALPHA` → {S1}; `ask zebra --since 2026-12-05` → {S2}; `ask zebra --exclude-session 22222222-2222-4222-8222-222222222222` → {S1}; with env `AI_HISTORY_EXCLUDE_SESSION=11111111-1111-4111-8111-111111111111`, `ask zebra` → {S2}. All with `--json`.
19. `ask "zebra parser" --json` → exactly 1 hit (S1): tokens are ANDed.
20. `ask pangolin --json` → 1 hit (S4); its `snippet` contains `[pangolin]` and is at most 300 characters long (shows the 2,198-char prompt was indexed in full and the snippet is cut).
21. Each hit's `resume` equals `cd "<cwd>" && claude --resume <session_id>`; for the S1 hit in criterion 15 that is `cd "D:\work\alpha" && claude --resume 11111111-1111-4111-8111-111111111111`. Human output of `ask zebra` (no `--json`) contains that same line.
22. `ask '"zebra' --json` (unbalanced quote, default mode) exits 0 with 2 hits; `ask '"zebra' --raw` exits 2 with a one-line stderr message and no `Traceback` in stderr.

**timeline**
23. After a fresh index, `timeline --json` returns sessions in the order S1, S2, S3, S4 with:
    - S1: `title` "Alpha refactor", `start` "2026-12-01T10:00:00.000Z", `end` "2026-12-01T11:00:03.000Z", `git_branch` "main", `prompts` 2, `subagent_messages` 2, `cwd` `D:\work\alpha`.
    - S2: `title` "Beta haiku", `git_branch` "feat/haiku", `prompts` 1, `subagent_messages` 0.
    - S3: `title` "Explain the walrus operator in Python and when assignment e…" (60 chars), `prompts` 1.
    - S4: `title` "Deep dive" (last custom-title wins), `prompts` 1, `cwd` `E:\deep`.
24. `timeline beta --json` → [S2, S3] in that order; `timeline ALPHA --json` → [S1]; `timeline nosuchproject --json` → `[]`, exit 0.

**files**
25. `files 11111111 --json` (prefix) returns `session_id` S1, `bash_calls` 1, `note` "Edits made through Bash are not tracked.", and `files` in this order: `D:\work\alpha\parser.py` (tools ["Edit"], count 2, first_seen "2026-12-01T10:00:05.000Z"), `D:\work\alpha\new_module.py` (["Write"], 1), `D:\work\alpha\helpers.py` (["Edit"], 1, from the subagent), `D:\work\alpha\nb.ipynb` (["NotebookEdit"], 1).
26. `files 22222222-2222-4222-8222-222222222222 --json` → `files` [], `bash_calls` 0, exit 0. `files deadbeef` exits 1. A prefix matching two sessions (create one by indexing a test file holding sessions `abcd0001-…` and `abcd0002-…`, then `files abcd`) exits 1 and stderr lists both ids.

**Output**
27. For every command in criteria 5–26 run with `--json`, stdout parses with a single `json.loads` (nothing else printed to stdout).

## Builder tasks

1. Delete the template files listed in "Scaffold mismatch"; update `pyproject.toml`, `.factory/project.json`, `__init__.py` docstring.
2. `paths.py`: root/DB resolution (flags > env > defaults, `default_db_path(environ, os_name)` pure), the inside-root guard using `Path.resolve()`.
3. `parse.py`: pure functions per "Parsing rules", plus unit tests on single lines.
4. `indexer.py`: schema (`files`, `messages` + FTS5 external-content or contentless table, `edits`, `titles`, `bash_calls`), FTS5 check, incremental run with one transaction per file, missing handling, counters.
5. `query.py`: `ask`, `timeline`, `files` queries per "Output shapes"; safe phrase quoting; prefix resolution.
6. `cli.py` + `__main__.py`: argparse subcommands, env vars, exit codes, human and `--json` output; open the DB read-only (`file:...?mode=ro`, `uri=True`) for `ask`/`timeline`/`files` after checking it exists.
7. Tests: `tests/test_parse.py`, `tests/test_index.py`, `tests/test_ask.py`, `tests/test_timeline_files.py`, with a shared `conftest.py` fixture that copies the fixture tree to `tmp_path` and runs the CLI in-process via `cli.main(argv)` (capture stdout/stderr with `capsys`). Cover criteria 4–27.
8. Rewrite `README.md` and `AGENTS.md` for the CLI; run lint and tests.

## Check on real data (does not block the build)

- `ai-history index` against the real `~/.claude/projects` on this PC: expect about 1,616 files, cold run well under a minute, warm run about 1 s; `other_types` should list the ~33 non-user/assistant types without errors. Record the numbers in README.
- Spot-check `ask`, `timeline factory` and `files <a recent session>` by eye.

## Out of scope

- MCP server, TUI, file watcher, hooks, web/REST API (the FastAPI template is removed on purpose).
- Indexing `tool_result` output, `thinking`, attachments, or other vendors' logs (Codex, Cursor).
- Attributing Bash-made edits to files, or showing diffs.
- Secret masking, trigram tokenizer, ranking beyond bm25 + recency.
- Resuming sessions automatically (we only print the command).
- Moving or renaming the project folder to `projects/internal/ai-history`.
- Any change to the transcript folder, ever (including cleanup or "undelete").
