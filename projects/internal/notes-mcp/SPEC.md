# SPEC: notes-mcp

Customer: **internal** · Template: `mcp-python` · Owner of plan: Atlas

## What it is and who it is for

`notes-mcp` is a local stdio MCP server that gives an AI assistant (Claude Code, Claude Desktop,
Copilot, Codex) read-only access to a folder of Markdown notes. The folder is set by the
`NOTES_DIR` environment variable in the MCP client config. The assistant can list the notes, read one
note in full, and run a full-text search across all of them to find the right note before reading
it. It is for factory team members who keep their notes, runbooks and decisions as `.md` files and
want their assistant to look things up there instead of being given the text by hand. It never writes,
moves or deletes files, and it never reads anything outside `NOTES_DIR`.

## Inputs used

- No `RESEARCH.md` or `REVERSE.md` exist for this job; the plan is based on the job description and
  the `mcp-python` scaffold (`src/notes_mcp/server.py`, `tests/test_server.py`, `AGENTS.md`).
- Scaffold conventions kept: SDK v2 `MCPServer`, Pydantic models for structured output, tests that use
  the in-process `mcp.Client`, no stdout output, config from the environment.

## Stack and how it runs

- Python >= 3.11, official MCP Python SDK v2 (`mcp>=2.3,<3`), Pydantic models; stdlib only for
  file walking and search (`pathlib`, `re`). No new runtime dependencies.
- Transport: stdio. Entry point `notes-mcp` = `notes_mcp.server:main`.
- Config: `NOTES_DIR` (required, absolute or relative path to the notes folder). It is read when a
  tool is called, not at import time, so tests can set it with `monkeypatch.setenv`.
- Commands (from `.factory/project.json`): install `python -m pip install -e ".[dev]"`;
  build `python -m ruff check . && python -m compileall -q src`; test `python -m pytest -q`.

## Definitions

- **Note**: a regular file under `NOTES_DIR` (recursive) whose suffix is `.md` or `.markdown`
  (case-insensitive). Hidden files and anything inside hidden directories (name starts with `.`,
  e.g. `.git`, `.obsidian`) are skipped.
- **Note path**: the path relative to `NOTES_DIR`, using `/` as the separator on every OS
  (e.g. `projects/alpha.md`). This is the ID that every tool takes and returns.
- **Title**: the text of the first line that starts with `# `; if there is none, the file name
  without its suffix.
- Files are read as UTF-8 with `errors="replace"`, so a bad byte never crashes a tool.

## Features

### F1. Configuration and safe path handling
A helper resolves `NOTES_DIR` and turns a note path into a real file. It refuses anything that
resolves (after `..` and symlinks) to a location outside `NOTES_DIR`, any absolute path, and any
non-Markdown file. Every refusal is a clear tool error, never a Python traceback.

### F2. `list_notes` tool
Lists notes, sorted by path. Optional `subfolder: str = ""` limits the listing to one folder
(validated like F1). Returns, per note: `path`, `title`, `size_bytes`, `modified` (ISO 8601 UTC).
Result is a Pydantic model `{notes: [...], count: int}`.

### F3. `read_note` tool
Takes `path: str` and returns `{path, title, content, size_bytes, modified}` with the full text.
Files larger than 1 MB are refused with an error naming the size limit.

### F4. `search_notes` tool
Full-text search over all notes. Inputs: `query: str` (required, non-empty after trimming),
`max_results: int = 20` (1-100), `case_sensitive: bool = False`. Match rule: every
whitespace-separated term in the query must appear in the note (AND), as a plain substring, not a
regex. Each hit returns `path`, `title`, `score` (total count of term occurrences) and up to 3
`matches`, each `{line: int (1-based), text: str (the line, trimmed, cut to 200 chars)}`. Results are
sorted by score descending, then path ascending, and the model reports `total_matches` (number of
matching notes before the `max_results` cut).

### F5. `note://{path}` resource
Exposes each note as a read-only MCP resource template `note://{path}` returning the note text
(`text/markdown`), using the same safety checks as F1/F3. Lets clients that browse resources attach
a note directly.

### F6. Docs and client config
README lists the three tools and the resource, the `NOTES_DIR` variable, and an example
`.mcp.json` / Claude Desktop config with `"env": {"NOTES_DIR": "..."}`. The placeholder
`text_stats` tool and its tests are removed.

## Acceptance criteria

Each can be checked on its own. "Fixture" means a temp folder made in tests containing
`a.md` (`# Alpha` heading, text with `apple` twice and `banana` once), `sub/b.markdown` (no heading,
text with `apple` once), `sub/notes.txt`, `.hidden/c.md`, and `.secret.md`.

1. `python -m pip install -e ".[dev]"` succeeds in a fresh venv, and
   `python -m ruff check . && python -m compileall -q src` exits 0.
2. `python -m pytest -q` exits 0, and the suite has at least one direct-function test and one
   `mcp.Client` test for each of `list_notes`, `read_note`, `search_notes`.
3. Through `Client`, `list_tools()` returns exactly `list_notes`, `read_note`, `search_notes`
   (no `text_stats`), and each has a non-empty description.
4. With `NOTES_DIR` set to the fixture, `list_notes` returns `count == 2` with paths
   `["a.md", "sub/b.markdown"]` in that order; `.txt`, `.hidden/c.md` and `.secret.md` are absent.
5. In that listing, `a.md` has title `Alpha`, `sub/b.markdown` has title `b`, and every item has
   an integer `size_bytes` and a `modified` string that `datetime.fromisoformat` parses.
6. `list_notes(subfolder="sub")` returns only `sub/b.markdown`; `list_notes(subfolder="..")`
   returns a tool error (`is_error` true over `Client`).
7. `read_note("a.md")` returns the exact file content and title `Alpha`.
8. `read_note` returns a tool error (not a crash, server keeps answering) for each of:
   `"missing.md"`, `"../outside.md"` (with a real file there), an absolute path,
   `"sub/notes.txt"`, and a `.md` file over 1 MB.
9. If the platform allows symlinks, a symlink inside `NOTES_DIR` pointing to a `.md` file outside it
   is refused by `read_note` and not listed by `list_notes` (test may skip when symlinks are not
   permitted, e.g. on Windows without developer mode).
10. `search_notes("apple")` returns both notes, `a.md` first (score 2) then `sub/b.markdown`
    (score 1), `total_matches == 2`, and each `matches` entry has the correct 1-based line number.
11. `search_notes("APPLE")` finds the same notes; `search_notes("APPLE", case_sensitive=True)`
    finds none.
12. `search_notes("apple banana")` returns only `a.md` (AND semantics).
13. `search_notes("a.p")` returns no hits (no regex), and `search_notes("   ")` returns a tool error.
14. `search_notes("apple", max_results=1)` returns 1 result with `total_matches == 2`;
    `max_results=0` or `101` returns a tool error.
15. With `NOTES_DIR` unset, or pointing to a folder that does not exist, every tool returns a tool
    error whose message names `NOTES_DIR`.
16. Reading resource `note://a.md` through `Client` returns the file text; `note://../x.md` errors.
17. A note containing invalid UTF-8 bytes can be listed, read and searched without an error.
18. Running `notes-mcp` with stdin closed exits without writing anything but protocol data to
    stdout (no `print` calls in `src/`: `grep -rn "print(" src` finds nothing).
19. README documents the 3 tools, the resource, `NOTES_DIR`, and a client config example with an
    `env` block; the CI workflow `.github/workflows/internal-notes-mcp.yml` passes on the PR.

## Task list

| # | Task | Owner | Done when |
|---|------|-------|-----------|
| 1 | Add `notes_mcp/notes.py`: `notes_root()`, `resolve_note(path)`, `iter_notes(root, subfolder)`, `note_title(text, path)` with the F1 rules; raise a `NotesError(ValueError)` with clear messages. | Relay | Unit tests for AC 4, 6, 8, 9, 15 pass. |
| 2 | Replace `text_stats` in `server.py` with `list_notes`, `read_note` (Pydantic result models, docstrings as descriptions). | Relay | AC 3-8 pass, including via `Client`. |
| 3 | Add `search_notes` (pure function `search(root, query, ...)` + tool wrapper). | Relay | AC 10-14, 17 pass. |
| 4 | Add `note://{path}` resource. | Relay | AC 16 passes. |
| 5 | Rewrite `tests/test_server.py` around a `tmp_path` fixture built in a `conftest.py`; drop `text_stats` tests. | Relay | AC 2 passes; `pytest -q` green on Windows locally. |
| 6 | Update README (tools table, `NOTES_DIR`, client config with `env`). | Herald | AC 19 (README part). |
| 7 | Review: run AC 1-19, check path-escape handling, open PR. | Sentinel | All criteria checked off in the PR description; CI green. |

Out of scope: writing/editing notes, front-matter parsing, ranking beyond term counts, file watching,
HTTP transport.
