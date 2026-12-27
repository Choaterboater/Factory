# Agent guide: ai-history-search-your

`ai-history`: a stdlib-only Python CLI that indexes Claude Code transcripts into SQLite FTS5
(read-only towards the transcripts). Customer `internal`. Python >= 3.11, src layout, package
`ai_history_search_your`, console script `ai-history = ai_history_search_your.cli:main`.

## Commands (run from this directory)

- Install: `python -m pip install -e ".[dev]"` (use a `.venv`)
- Lint: `python -m ruff check .` (`--fix` to auto-fix)
- Test: `python -m pytest -q`
- Run: `ai-history --help` or `python -m ai_history_search_your --help`

Always run lint and test before you commit; CI runs the same commands.

## Rules

- **Never write under the transcript root.** Open transcripts with `"rb"` only; keep the
  `paths.is_inside` guard in `index`; open the DB with `mode=ro` for query commands.
- No runtime dependencies. Test/lint tools go in the `dev` extra.
- `parse.py` stays pure (no I/O). Unknown record types are counted, never raised.
- `--json` output: exactly one JSON document on stdout. Errors go to stderr as one line, with exit
  code 1 (not found/missing DB/no FTS5) or 2 (usage, DB inside root, bad `--raw` query).
- `tests/fixtures/projects/**` is committed test data with pinned sha256 values (see
  `tests/test_index.py`). Do not edit it; add new cases by writing files in `tmp_path`.
- Tests must use the `root`/`db`/`run`/`indexed` fixtures in `tests/conftest.py` and must never
  read the real `~/.claude`. `conftest` env isolation is autouse.
- `conftest` is pinned as ruff `known-first-party`, so import sorting is stable everywhere.
- CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
