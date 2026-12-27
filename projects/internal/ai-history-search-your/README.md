# ai-history

Search your own Claude Code transcripts locally, read-only. `ai-history` builds an SQLite FTS5
index over `~/.claude/projects/**/*.jsonl` and answers three questions:

- **"What did I ask an AI to do about X?"** with `ask`
- **"What sessions happened in this project?"** with `timeline`
- **"What files did this session change?"** with `files`

It indexes only what you typed (`user` text) and what the assistant visibly said (`assistant`
text blocks). It skips tool output, thinking and images. Any other record type (`attachment`,
`api-request`, `cost-state`, and so on) is counted and skipped, never treated as an error. Broken
lines (invalid JSON or UTF-8, truncated last lines) are counted as `bad_lines`.

Python ≥ 3.11 with the standard library only (`sqlite3` with FTS5). The idea comes from
mcncarl/Reed; no code was taken from it.

## Install

```sh
python -m venv .venv
.venv\Scripts\activate          # POSIX: . .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Run

```sh
ai-history index                               # first run parses everything; later runs only changed files
ai-history ask "rate limit"                    # your prompts that contain both words
ai-history ask retry --role all --include-subagents --since 2026-12-01
ai-history ask "NEAR(sqlite wal, 5)" --raw     # FTS5 query syntax, passed through unchanged
ai-history timeline factory                    # sessions whose cwd contains "factory", oldest first
ai-history files 99d5fb47                      # files a session edited (full id or unique prefix)
python -m ai_history_search_your --help        # same CLI without the console script
```

Each `ask` hit prints a ready-to-paste `cd "<cwd>" && claude --resume <session_id>` line.

Every command accepts `--db PATH` and `--json`. With `--json`, stdout holds exactly one JSON
document.

| Command | Flags |
|---|---|
| `index` | `--root PATH` |
| `ask QUERY` | `--role user\|assistant\|all` (default `user`), `--include-subagents`, `--entrypoint E`, `--project SUBSTR`, `--since YYYY-MM-DD`, `--exclude-session ID` (repeatable), `--limit N` (default 20), `--raw` |
| `timeline [PROJECT]` | PROJECT: case-insensitive substring of the session cwd |
| `files SESSION` | SESSION: full id or unique prefix |

Without `--raw`, each word of the query is quoted as an FTS5 phrase and the words are ANDed, so
no input can cause an FTS syntax error.

### Settings

| Setting | Flag | Env var | Default |
|---|---|---|---|
| Transcript root | `--root` | `AI_HISTORY_ROOT` | `~/.claude/projects` |
| Index DB | `--db` | `AI_HISTORY_DB` | Windows: `%LOCALAPPDATA%\ai-history\index.db`; else `$XDG_DATA_HOME/ai-history/index.db` or `~/.local/share/ai-history/index.db` |
| Sessions hidden from `ask` | `--exclude-session` | `AI_HISTORY_EXCLUDE_SESSION` (comma-separated) | none |

A flag overrides its env var.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Success, including zero hits |
| 1 | No index DB yet (run `ai-history index`; the DB is not created), session not found or prefix ambiguous (stderr lists the matches), SQLite without FTS5 |
| 2 | Usage error, DB path inside the transcript root, FTS syntax error with `--raw` |

## Read-only guarantee

- Transcripts are opened with `open(path, "rb")` and nothing else. The tool never creates,
  changes or deletes anything under the root (a test snapshots the whole tree before and after).
- `index` refuses (exit 2) to put the DB inside the transcript root.
- `ask`, `timeline` and `files` open the DB with `mode=ro`.
- Claude Code deletes old transcripts after about 30 days. When a transcript disappears, its rows
  are kept and stay searchable. `ask` marks those hits `source_missing: true`.
- A file is re-parsed only when its size or mtime changes. Its rows are replaced in one
  transaction.

`files` lists `Edit`, `Write` and `NotebookEdit` calls, including those made by subagents. Edits
made through Bash are not tracked; only the number of Bash calls is reported.

## Test

```sh
python -m ruff check .
python -m pytest -q
```

Tests copy the made-up transcripts in `tests/fixtures/projects/` to a temp folder and run the CLI.
The fixtures include broken lines, unknown record types, a sidechain file, a file with two sessions
and a depth-5 file. Tests never read the real `~/.claude`. Some acceptance tests run the installed
`ai-history` console script in a subprocess, so run the install step first. The full run takes
about 20 s.

### Results (2026-12-27, Python 3.14.0, Windows 11)

- Fresh install in a new venv, in a copy of the project without `.venv` or caches:
  `pip install -e ".[dev]"` exit 0, `ruff check .` clean, **82 passed** in 18 s, no skips.
- Same result in the project's own `.venv`: 82 passed.
- By file: `test_acceptance.py` 31, `test_index.py` 18, `test_ask.py` 14,
  `test_timeline_files.py` 7, `test_parse.py` 6, `test_cli.py` 3, `test_paths.py` 3.
- CI (`.github/workflows/internal-ai-history-search-your.yml`, Ubuntu, Python 3.12) runs the
  same install, lint and test commands.

## What testing and review found

**TESTS.md (Sentinel): PASS.** Each of the 27 spec criteria has its own test in
`tests/test_acceptance.py`. In a planted-bug check, 7 of 10 deliberate bugs were caught. The other
3 cannot change output. A read-only run on the real transcripts (1,620 files) gave the same message
count (12,177) as a separate script applying the same rules, so nothing is dropped or duplicated.

**REVIEW.md (Sentinel): PASS, nothing blocking.** The reviewer confirmed the read-only guarantees,
the parsing rules, incremental re-indexing and safe query quoting (`?`, `c++`, `it's`, `NOT`,
`zebra OR` and similar all exit 0).

### Known limitations (review items marked "Later")

1. If Claude Code deletes or locks a transcript while `index` is running, the run stops with a
   `FileNotFoundError`/`PermissionError` traceback. Files indexed before that point stay
   committed. Run `ai-history index` again.
2. If the `--db` folder can't be created (for example, a parent path is a file), `index` prints a
   Python traceback instead of a one-line error, though it still exits 1. Checked by hand: it fails
   with `FileExistsError`.
3. When a session prefix is ambiguous, the error lists one matching id per line, so it is not a
   single line.
4. `--since` compares timestamp strings. This is correct for Claude Code's UTC `…Z` timestamps,
   the only format seen in real data.
5. The `missing` count from `index` is the total of missing transcripts in the DB, not just the
   ones that disappeared during this run.

## Measured on the factory PC (2026-12-27)

Real `~/.claude/projects`, DB in a temp folder:

- 1,619 files. The cold index took 24 s and made a 60 MB DB; the warm re-run took 0.37 s;
  `ask` returns in 0.2 s.
- 124,016 assistant and 75,404 user records gave 12,172 indexed messages. Most records hold only
  `tool_use`, `tool_result` or `thinking` blocks, which are not indexed. A separate scan counted
  12,173 records with text; the live transcript grew while the scans ran.
- 31 other record types were counted and skipped, with 0 bad lines.

## Layout

```
src/ai_history_search_your/paths.py    root/DB resolution, inside-root guard
src/ai_history_search_your/parse.py    pure line -> rows parsing
src/ai_history_search_your/indexer.py  schema, FTS5 check, incremental index
src/ai_history_search_your/query.py    ask / timeline / files queries
src/ai_history_search_your/cli.py      argparse CLI, exit codes, output
tests/                                 pytest; fixtures/projects is committed test data (do not edit)
```
