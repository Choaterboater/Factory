# notes-mcp

A local stdio MCP server that gives an AI assistant (Claude Code, Claude Desktop, Copilot, Codex)
**read-only** access to a folder of Markdown notes. The assistant can list the notes, read one in
full and run a full-text search across all of them. It never writes, moves or deletes files, and
it never reads anything outside the folder set by `NOTES_DIR`.

Customer: **internal** · Template: `mcp-python` (official MCP Python SDK v2)

## Install, test, run

Requires Python 3.11+. Run from this folder:

```sh
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"

python -m ruff check . && python -m compileall -q src   # lint / build check
python -m pytest -q                                      # tests

NOTES_DIR=/path/to/notes notes-mcp   # start the server on stdio
# PowerShell: $env:NOTES_DIR = "C:\path\to\notes"; notes-mcp
```

The server speaks MCP over stdin/stdout, so it waits silently for a client. Logs go to stderr.

## Configuration

| Variable | Required | Meaning |
|----------|----------|---------|
| `NOTES_DIR` | yes | Folder of notes (absolute, or relative to the server's working directory). Read on every call, so a missing or wrong value shows up as a tool error that names `NOTES_DIR`. |

A **note** is any `.md` or `.markdown` file under `NOTES_DIR` (recursive, case-insensitive suffix).
Hidden files and folders (`.git`, `.obsidian`, `.secret.md`, ...) are skipped. A note is
identified by its path relative to `NOTES_DIR` with `/` separators, e.g. `projects/alpha.md`.
Its **title** is the first `# ` heading, or the file name without its suffix.

## Tools

| Tool | Input | Output |
|------|-------|--------|
| `list_notes` | `subfolder: str = ""` | `{notes: [{path, title, size_bytes, modified}], count}`, sorted by path; `modified` is ISO 8601 UTC |
| `read_note` | `path: str` | `{path, title, content, size_bytes, modified}`; notes over 1 MB are refused |
| `search_notes` | `query: str`, `max_results: int = 20` (1-100), `case_sensitive: bool = False` | `{query, results: [{path, title, score, matches: [{line, text}]}], total_matches}` |

`search_notes` matches every whitespace-separated term as a plain substring (AND, no regex). `score`
is the total number of term occurrences. Results are sorted by score, then path, with up to 3
matching lines each (1-based line numbers, cut to 200 characters). `total_matches` counts the
matching notes before the `max_results` cut.

## Resource

| URI template | Content |
|--------------|---------|
| `note://{+path}` (e.g. `note://projects/alpha.md`) | The note text, `text/markdown` |

## Safety

The server refuses absolute paths, `..`, hidden paths, non-Markdown files, missing files, files
over 1 MB, and anything that resolves outside `NOTES_DIR` (including symlinks). Each refusal comes
back as a clear tool error (`is_error: true`), and the server keeps running. Files are decoded as
UTF-8 with bad bytes replaced, so a broken file never crashes a call.

Folder aliases (directory symlinks and NTFS junctions) inside `NOTES_DIR` are never walked by
`list_notes` or `search_notes`. Each note appears once, under its real path, and alias loops
cannot hang the server. `NOTES_DIR` itself may be an alias, an 8.3 short name or written in a
different case.

## Use it from an MCP client

Point the client at the venv's `notes-mcp` script and pass `NOTES_DIR` in `env`.

Claude Code (`.mcp.json` in your project) or Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "notes": {
      "command": "/absolute/path/to/notes-mcp/.venv/bin/notes-mcp",
      "env": { "NOTES_DIR": "/absolute/path/to/your/notes" }
    }
  }
}
```

On Windows, use `C:\\path\\to\\notes-mcp\\.venv\\Scripts\\notes-mcp.exe` as the command.

VS Code / Copilot (`.vscode/mcp.json`):

```json
{
  "servers": {
    "notes": {
      "type": "stdio",
      "command": "/absolute/path/to/notes-mcp/.venv/bin/notes-mcp",
      "env": { "NOTES_DIR": "/absolute/path/to/your/notes" }
    }
  }
}
```

Claude Code CLI: `claude mcp add notes --env NOTES_DIR=/path/to/notes -- /path/to/.venv/bin/notes-mcp`

To debug interactively, use the MCP Inspector:
`npx @modelcontextprotocol/inspector -e NOTES_DIR=/path/to/notes .venv/bin/notes-mcp`

## Verification status (2026-12-18)

Ran on Windows 11, Python 3.14, in the project `.venv`:

- `python -m pip install -e ".[dev]"`: exit 0
- `python -m ruff check .`: `All checks passed!`; `python -m compileall -q src`: exit 0
- `python -m pytest -q`: **135 passed**, 0 skipped (symlink and junction tests included)
- `notes-mcp` with closed stdin: exits 0 and writes nothing to stdout

[TESTS.md](TESTS.md) (QA, round 7) checks acceptance criteria 1-18 and all of them **pass**,
including symlink and junction escapes, alias loops and 150 seeded random alias layouts. A
mutation check showed the alias tests fail when the fix is removed. [REVIEW.md](REVIEW.md) (round 8)
found **no blocking issues**. [FIXES.md](FIXES.md) is the fix log.

Open items:

- AC 19 (CI green on the PR) still has to be confirmed once the PR is open. The workflow is
  `.github/workflows/internal-notes-mcp.yml` at the repository root.
- The junction tests only run on Windows, so a `windows-latest` CI job is recommended.
