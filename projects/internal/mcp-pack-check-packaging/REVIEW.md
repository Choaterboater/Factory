PASS

# REVIEW: mcp-pack-check (Sentinel, 2026-12-26)

Reviewed `src/mcp_pack_check_packaging/{checks,probe,install,cli}.py` against SPEC.md and AGENTS.md. I changed no code.

## What I checked

- Gates, rerun: `ruff check .` clean, `compileall -q src` exit 0, `pytest -q` gave **63 passed in 82 s**.
- A live `mcp-pack-check ../notes-mcp` gave the 13 rows in spec order, all PASS, `RESULT: PASS (13 passed, 0 failed, 0 warned, 0 skipped)`, exit 0.
- Criterion 8: `git status --porcelain --ignored -- ../notes-mcp tests/fixtures` shows only the untracked project folder (shipped later). No ignored build artefacts.
- Temp cleanup: after the suite and the live run, `%TEMP%` has 0 `mcp-pack-check-*` entries.
- I read the code against the spec rules:
  - Row order and the SKIP chain: rows 8 and 9 still run when 4 or 5 fails.
  - The 6-space indent on detail lines.
  - The 1 to 1024 UTF-8 byte rule.
  - The meta-schema check runs before the object-root rule, and unknown keywords pass.
  - The `nextCursor` loop is capped at 20 pages.
  - Responses with a non-matching id, and server-to-client requests, are ignored.
  - Reader threads put an `_EOF` sentinel on the queue, so the main thread never does a blocking read.
  - Every wait has a timeout, and the `finally` always kills the server.
  - `script_path` never falls back to PATH.
  - The server gets only `minimal_env`, matched case-insensitively for Windows.
  - pip runs with the parent env, `PIP_DISABLE_PIP_VERSION_CHECK=1` and `PYTHONPATH`/`PYTHONHOME` removed.
  - Usage errors exit 2 with nothing on stdout.
  - `--keep-venv` prints the path to stderr.

No bug on spec-covered or ordinary input, and no skipped or faked acceptance criterion.

## Later

- `checks.py:84`: when `$schema` is not a string (for example `{"$schema": 5, "type": "object"}`), `validator_for` raises `AttributeError`. That escapes `probe()` and the CLI dies with a traceback. The server is still killed by the `finally`. Fix: catch `Exception` around `validator_for`/`check_schema` and return FAIL with the message.
- `probe.py:146-154`: if the server spawns a grandchild that inherits stdout and survives the kill, `_out.join(timeout=2)` times out. The `pipe.close()` call can then block on Windows, because `BufferedReader.close()` waits for the reader thread. Fix: skip `close()` when the reader thread is still alive (the threads are daemon threads), or kill the process tree.
- `probe.py:108`: a reply whose `id` comes back as a string (`"1"`) is ignored, and the request times out. Matching `str(id)` would be more forgiving. The spec doesn't ask for it.
- `probe.py:281`: a tool name containing whitespace yields a `schema:<name>` row that doesn't match the row regex `(\S+)`. Fix: replace whitespace in names, or quote it.
- `install.py:153`: for setuptools targets, pip ≥ 21.3 builds in-tree and can leave `build/` or `*.egg-info` in the source folder. The targets here (hatchling) are unaffected. A later fix would copy the project to the temp dir before installing.
- `probe.py:265-274`: when the 20-page cap is reached and `nextCursor` is still present, the remaining pages are dropped silently. A WARN would be clearer.
