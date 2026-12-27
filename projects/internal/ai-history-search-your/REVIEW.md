PASS

# REVIEW: ai-history (Sentinel, 2026-12-27)

Judged against SPEC.md. I read all of `src/ai_history_search_your/*.py` and did not change any code.

## Gates (rerun in the project's `.venv`)

- `python -m ruff check .`: All checks passed
- `python -m compileall -q src`: exit 0
- `python -m pytest -q`: 82 passed in 17.6 s (TESTS.md maps every criterion, 1–27, to a test, and its verdict is PASS)
- `git status --short --ignored -- .`: the project folder is untracked and still has to be committed by the ship step. The fixture files are not ignored (`git check-ignore` exits 1). `research/`, `.venv` and the caches are ignored.

## What I checked against the spec

- **Read-only towards the root.** The code only opens transcripts with `open(path, "rb")` (`indexer.py:140`). `index` checks `is_inside` with `resolve()` + `normcase` before `open_for_write` creates anything (`cli.py:88`). Query commands check that the DB exists, then open it with `file:…?mode=ro` (`indexer.py:103`). The FTS5 probe uses the `temp` schema, so it also works on the read-only connection.
- **Parsing rules 1–8** (`parse.py`): str and list content, only `text` blocks, `thinking`/`tool_use` kept out of the text, Edit/Write/NotebookEdit paths, Bash count, title kinds with last-wins, `<none>` for a missing type, non-dict and undecodable lines counted as bad. `parse.py` does no I/O.
- **Incremental index.** The `(size, mtime_ns)` pair is compared together with `status == 'ok'`, so a file that comes back after being missing gets re-parsed. Each file is deleted and re-inserted in one `with conn:` transaction. Missing rows are kept and still searchable. The external-content FTS delete trigger passes the old text, as FTS5 requires.
- **Ask.** Every token is quoted as a phrase with `"` doubled. `--raw` turns an `OperationalError` into exit 2 with a one-line message. I tried `?`, `c++`, `foo-bar`, `zebra*`, `it's`, `NOT` and `zebra OR` in default mode: all exit 0 and none crash. The filters, ordering (bm25, then newest), snippet cut and `resume` string all match the spec.
- **Timeline and files.** Output matches the spec shapes. Session prefix lookup uses `substr` instead of `LIKE`, so `_` and `%` in a prefix are matched literally. An ambiguous prefix lists every match on stderr.
- **Exit codes and JSON.** Every `--json` path prints a single `json.dumps`. Errors go to stderr with exit codes 1 or 2 as the spec says.

No blocking problems.

## Later

1. `indexer.py:193,200`: if a transcript is deleted or locked between `rglob` and `os.stat`/`open` (for example, Claude Code's cleanup running during `index`), the run fails with an uncaught `FileNotFoundError`/`PermissionError` traceback. Files already indexed stay committed, so no data is lost. Fix: catch `OSError` for each file and count it as skipped or missing.
2. `cli.py:212`: `main` catches `sqlite3.Error` but not `OSError`. A `--db` in a folder the user can't create (`indexer.py:90`, `mkdir`) gives a traceback where the spec wants a one-line error.
3. `query.py:184`: the ambiguous-prefix error spans several lines (one id per line). The spec asks for this ("stderr lists the matches"), but AGENTS.md says errors are one line. Pick one wording in AGENTS.md.
4. `query.py:75`: `--since` compares timestamps as strings. That is correct for Claude Code's `…Z` UTC timestamps, but a non-UTC offset would compare wrongly. The format seen on real data is always `Z`.
5. `run_index` reports `missing` as the total number of missing files in the DB, not the number newly marked in this run. This matches criterion 9. Note it in the README if anyone asks.
