# SPEC: `mcp-pack-check`, a packaging smoke test for our Python MCP servers

Owner of plan: Atlas · Builder: next pipeline step · Date: 2026-12-26
Based on `RESEARCH.md` (Scout, 2026-12-26). Section 4 there holds measured facts; don't re-derive them.
Technique from davynaut/mcp-compat (MIT); **no code copied**. Say so in the README.

## Read first: two mismatches with the scaffold

| Topic | Job / template says | Decision |
|---|---|---|
| Folder | Job: `projects/internal/mcp-pack-check/` | Build **here**, in `projects/internal/mcp-pack-check-packaging/`. The pipeline scaffolded this folder, and the untracked workflow `.github/workflows/internal-mcp-pack-check-packaging.yml` is path-filtered to it. Note this in the README. Don't rename. |
| Template | `mcp-python` = a stdio **server** with a `text_stats` demo tool | The job needs a **CLI**. Delete `src/mcp_pack_check_packaging/server.py` and `tests/test_server.py`. Drop the `mcp` runtime dependency (the checker talks raw JSON-RPC). The CLI prints its table to **stdout**, which is correct for a CLI. AGENTS.md rule 4 covers stdio servers only. Rewrite AGENTS.md to describe the CLI. |

Keep the distribution name `mcp-pack-check-packaging` and the import package `mcp_pack_check_packaging`
so `.factory/project.json` and the workflow keep working.

## What it does, and who it is for

`mcp-pack-check <project-folder>` installs a Python MCP server the way an MCP client's user would, then proves
the installed command works. It reads `[project.scripts]` from the folder's `pyproject.toml`, creates a fresh
temporary venv, and runs a **non-editable** `pip install <folder>` into it. It then starts the console script
from that venv's scripts directory (never from PATH) over stdio and sends `initialize`,
`notifications/initialized` and `tools/list`. It checks that every tool's `inputSchema` is valid JSON Schema
2020-12 with an object root, that every tool has a description of 1 to 1024 UTF-8 bytes, that stdout carries
only JSON-RPC, and that the server exits cleanly with code 0 when stdin closes. It prints a PASS/FAIL table
and exits 1 if any check fails. It is for the factory: Relay's future servers and every `mcp-python`
template project. It catches "the tests pass but the installed command is broken" (wrong entry point, a
package missing from the wheel, an unpinned dependency), which in-repo `python -m` tests miss.

## Language, framework, how it runs

- Python ≥ 3.11, stdlib only (`venv`, `subprocess`, `threading`, `tomllib`, `json`, `tempfile`, `argparse`)
  plus **`jsonschema>=4.18`** as the only runtime dependency. Dev: `pytest>=8`, `ruff>=0.6`.
- Install: `python -m pip install -e ".[dev]"` · Lint/build: `python -m ruff check . && python -m compileall -q src` · Test: `python -m pytest -q`
- Run: `mcp-pack-check <folder>`, `mcp-pack-check-packaging <folder>` (same function; the second name keeps
  `project.json`'s `run` command valid) or `python -m mcp_pack_check_packaging <folder>`.
- The install step needs network access to PyPI (pip downloads `hatchling` and the target's dependencies).
  This PC has it. pip's normal user cache stays on, so repeat runs are faster.

### CLI

```
mcp-pack-check PROJECT_DIR [--script NAME] [--env KEY=VALUE]... [--json]
               [--timeout SECONDS(20)] [--exit-timeout SECONDS(10)] [--install-timeout SECONDS(600)]
               [--protocol-version STR(2025-06-18)] [--keep-venv]
```

Exit codes: **0** = no FAIL rows (WARN/SKIP allowed) · **1** = at least one FAIL row · **2** = usage error.
Usage errors are: `PROJECT_DIR` is not a directory, it has no `pyproject.toml`, the TOML doesn't parse, or an
`--env` value has no `=`. Print a one-line message to stderr, print no table, and exit 2.

### Output format (fixed so tests can parse it)

One line per check, in the order below: `<STATUS>  <check>  <detail>`. STATUS is one of `PASS`, `FAIL`,
`WARN`, `SKIP` (all 4 characters). The check name is left-justified and padded to the longest name. Fields
are separated by two spaces. The last line is:

```
RESULT: PASS (P passed, F failed, W warned, S skipped)
```

or `RESULT: FAIL (...)` with the same counts. Regex for a row: `^(PASS|FAIL|WARN|SKIP)  (\S+)\s+(.*)$`.
A FAIL detail may span extra lines (the stderr tail). Indent those lines by 6 spaces so they never match the regex.

`--json` prints instead a single JSON object to stdout:
`{"project": "<abs path>", "script": "<name or null>", "ok": <bool>, "checks": [{"name": "...", "status": "PASS|FAIL|WARN|SKIP", "detail": "..."}]}`.
The exit codes are the same.

### Check rows, in order

| # | name | PASS when | otherwise |
|---|---|---|---|
| 1 | `entry-point` | `[project.scripts]` has exactly one entry, or `--script NAME` names one of them. Detail: `name = module:func` | FAIL: none declared / several without `--script` (list them) / `--script` not found |
| 2 | `install` | the venv is created and `<venv-python> -m pip install <folder>` (non-editable) exits 0 within `--install-timeout`. Detail: seconds taken | FAIL with the last 20 lines of pip's stderr |
| 3 | `script-found` | `<venv>/Scripts/<name>.exe` (Windows) or `<venv>/bin/<name>` (POSIX) exists. **No PATH fallback** | FAIL: expected path |
| 4 | `initialize` | a JSON-RPC result arrives for `initialize` within `--timeout`. Detail: `protocol <ver>, server <name> <version>`. Accept whatever version the server returns | FAIL on error response, timeout or early process exit. Detail = reason + exit code (if exited) + last 20 stderr lines |
| 5 | `tools/list` | a result arrives. Follow `nextCursor`, up to 20 pages. Detail: `N tools` | WARN if 0 tools; FAIL on error, timeout or exit (same detail as row 4) |
| 6 | `schema:<tool>` (one per tool, in server order) | `inputSchema` is a dict, the root `type == "object"`, and `jsonschema.validators.validator_for(schema, default=Draft202012Validator).check_schema(schema)` raises nothing | FAIL: `inputSchema missing/null`, `root type must be "object"` or the first line of the `SchemaError` message (≤ 200 chars) |
| 7 | `description:<tool>` (one per tool) | `description` is a non-empty string of **1 to 1024 UTF-8 bytes**. Detail: `N bytes` | FAIL: `missing` or `N bytes > 1024` |
| 8 | `clean-exit` | after stdin is closed, the process exits within `--exit-timeout` with code **0**, and its stderr contains no `Traceback` | FAIL: `did not exit within Ns (killed)`, `exit code N` or `Traceback in stderr` |
| 9 | `stdout-clean` | every non-blank stdout line the server wrote parsed as a JSON object | FAIL: the first bad line (≤ 120 chars) |

When a row FAILs, every later row that depends on it is `SKIP` with detail `skipped: <row> failed`.
Rows 2 to 9 depend on 1; 3 to 9 on 2; 4 to 9 on 3; 5 to 7 on 4; 6 and 7 on 5. Rows 8 and 9 still run
when 4 or 5 fails, as long as the process was started (a crashed process gets its real exit code reported in `clean-exit`).
Messages from the server with no matching `id` (notifications, log messages) are ignored, but still count for `stdout-clean`.

### Environment and cleanup

- The server process gets a **minimal environment**: only `PATH`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`, `TEMP`,
  `TMP`, `TMPDIR`, `HOME`, `USERPROFILE`, `LANG` (whichever exist), plus `PYTHONIOENCODING=utf-8`, plus every
  `--env KEY=VALUE`. pip runs with the normal environment (proxies, cache) plus `PIP_DISABLE_PIP_VERSION_CHECK=1`.
- The venv lives in `tempfile.mkdtemp(prefix="mcp-pack-check-")`. It is always deleted at the end, even after a
  failure (kill the server first; on Windows retry `rmtree` up to 5 times, 0.5 s apart). `--keep-venv` keeps it
  and prints its path to **stderr**.
- stdout and stderr of the server are each read by their own thread. Never call a blocking `readline()` on the
  main thread (Windows can't `select` on pipes).

## Features

1. **Clean install of the declared entry point:** pyproject parsing, temp venv, non-editable pip install, and
   locating the script in the venv only (rows 1 to 3).
2. **Raw JSON-RPC stdio probe with hard timeouts:** initialize, initialized, paginated tools/list, the stderr tail
   on failure, the stdout pollution check, and clean exit on EOF (rows 4, 5, 8, 9).
3. **Tool metadata checks:** the 2020-12 meta-schema plus an object root, and the 1 to 1024 byte description budget (rows 6 and 7).
4. **Report:** the fixed text table or `--json`, exit codes 0, 1 and 2, the minimal server environment, and temp-dir cleanup.
5. **Proof fixtures:** two tiny installable projects under `tests/fixtures/` that must fail, plus notes-mcp, which must pass.

## Module layout (suggested; the builder may adjust)

- `src/mcp_pack_check_packaging/checks.py`: pure functions `read_scripts(pyproject: Path) -> dict[str, str]`,
  `pick_script(scripts, name) -> (status, detail, chosen)`, `check_schema(schema) -> (status, detail)`,
  `check_description(desc) -> (status, detail)`, `minimal_env(extra: dict) -> dict`.
- `src/mcp_pack_check_packaging/probe.py`: `probe(cmd: list[str], env, timeout, exit_timeout, protocol_version) -> list[Row]`.
  It takes **any command**, so tests can probe a plain `python fake_server.py` without installing.
- `src/mcp_pack_check_packaging/install.py`: `make_venv`, `pip_install` and `script_path`. Each is a small helper
  that tests can monkeypatch.
- `src/mcp_pack_check_packaging/cli.py`: argparse, orchestration, rendering, exit code. `__main__.py` calls `cli.main()`.
- `tests/fakes/fake_server.py`: a stdlib-only JSON-RPC stdio server whose behaviour comes from `argv[1]`
  (`ok`, `bad-schema`, `long-desc`, `no-desc`, `noisy-stdout`, `hang-on-eof`, `crash-at-start`, `never-answer`,
  `exit-nonzero`, `env-probe`, `paged`). `env-probe` puts `os.environ.get("PACKCHECK_SECRET_PROBE", "absent")`
  into its single tool's description.

### Fixtures (real installable projects, **stdlib only**, so no `mcp` download and fast installs)

- `tests/fixtures/broken_entry/`: `pyproject.toml` (hatchling, name `packcheck-broken-entry`,
  `[project.scripts] packcheck-broken-entry = "packcheck_broken_entry.server:mian"`). It has
  `src/packcheck_broken_entry/server.py`, which defines `main()` only. It installs fine and then fails at startup with
  `ImportError: cannot import name 'mian'`.
- `tests/fixtures/bad_schema/`: name `packcheck-bad-schema`, script `packcheck-bad-schema = "packcheck_bad_schema.server:main"`.
  A self-contained stdlib JSON-RPC server (it may copy the logic of `fake_server.py`) that answers
  `initialize`, `tools/list` with one tool `bad_tool` (description `"Has an invalid schema."`, `inputSchema`
  `{"type": "objekt"}`), and exits 0 on stdin EOF.

## Acceptance criteria

All criteria are run from `projects/internal/mcp-pack-check-packaging/` in its `.venv`, on this PC (network on).
"The test suite" is `python -m pytest -q`. Criteria marked **[slow]** do a real install; their pytest tests
carry `@pytest.mark.slow` (register the marker in `pyproject.toml`), still run by default, with a timeout of 300 s each.

**Setup and hygiene**

1. `python -m pip install -e ".[dev]"` succeeds; `python -m ruff check .` reports no errors; `python -m compileall -q src` exits 0.
2. `python -m pytest -q` passes with 0 failures and 0 errors, and finishes in under 10 minutes.
3. `src/mcp_pack_check_packaging/server.py` and `tests/test_server.py` no longer exist. `pyproject.toml` declares
   `jsonschema>=4.18` and does **not** declare `mcp` under `[project].dependencies`. `[project.scripts]` has
   `mcp-pack-check` and `mcp-pack-check-packaging`, both pointing at `mcp_pack_check_packaging.cli:main`.
4. `mcp-pack-check --help`, `mcp-pack-check-packaging --help` and `python -m mcp_pack_check_packaging --help` each exit 0 and list `--script`, `--env`, `--json` and `--keep-venv`.

**Must-pass target and must-fail fixtures** (the core of the job)

5. **[slow]** `mcp-pack-check ../notes-mcp` exits **0**. Its rows are, in this order: `entry-point`, `install`,
   `script-found`, `initialize`, `tools/list`, `schema:list_notes`, `schema:read_note`, `schema:search_notes`,
   `description:list_notes`, `description:read_note`, `description:search_notes`, `clean-exit`, `stdout-clean`
   (13 rows), all `PASS`. The `entry-point` detail contains `notes-mcp = notes_mcp.server:main`, the `tools/list`
   detail contains `3 tools`, and the last line starts with `RESULT: PASS (13 passed, 0 failed, 0 warned, 0 skipped)`.
   (All `schema:` rows come first, then all `description:` rows, each group in the order the server lists the tools.)
6. **[slow]** `mcp-pack-check tests/fixtures/broken_entry` exits **1**. `entry-point`, `install` and `script-found` are PASS,
   `initialize` is FAIL, and the full stdout contains `mian` (from the stderr tail). `clean-exit` is FAIL with a non-zero
   exit code in its detail, and `tools/list` is SKIP. The command returns in under 120 s on a warm pip cache (no hang).
7. **[slow]** `mcp-pack-check tests/fixtures/bad_schema` exits **1**. `schema:bad_tool` is the **only** FAIL row, and
   every other row (`entry-point`, `install`, `script-found`, `initialize`, `tools/list`, `description:bad_tool`,
   `clean-exit`, `stdout-clean`) is PASS. The last line starts with `RESULT: FAIL (8 passed, 1 failed, 0 warned, 0 skipped)`.
8. **[slow]** After criteria 5 to 7 run in the test suite, `git status --porcelain -- ../notes-mcp tests/fixtures`
   prints nothing (pip left no build artefacts in the source trees). Check it by hand after the suite.
9. **[slow]** Temp cleanup: a test runs the CLI as a subprocess on `tests/fixtures/bad_schema` with `TEMP`, `TMP` and
   `TMPDIR` set to a fresh pytest `tmp_path`. Afterwards `tmp_path` contains no `mcp-pack-check-*` entry. With
   `--keep-venv` added, one such directory remains, its path is printed on stderr, and the test deletes it.

**Probe behaviour (fast: `probe()` driven against `tests/fakes/fake_server.py` via `sys.executable`, no install)**

10. `ok` → rows `initialize`, `tools/list`, `schema:*`, `description:*`, `clean-exit` and `stdout-clean` are all PASS.
11. `crash-at-start` (writes a traceback to stderr and exits 3 before reading stdin) → `initialize` FAIL with
    `3` and the traceback's last line in its detail; `tools/list` SKIP; `clean-exit` FAIL mentioning `exit code 3`.
12. `never-answer` (reads stdin, never replies) with `timeout=1` → `initialize` FAIL containing `timeout`, returned within 15 s total.
13. `hang-on-eof` (answers normally, ignores EOF, sleeps forever) with `exit_timeout=1` → `clean-exit` FAIL containing
    `did not exit within`. The process is killed: its PID is no longer running when `probe()` returns.
14. `exit-nonzero` (answers normally, exits 2 on EOF) → `clean-exit` FAIL containing `exit code 2`.
15. `noisy-stdout` (prints `hello from server` on stdout before replying) → `stdout-clean` FAIL with detail containing
    `hello from server`. `initialize` still PASSes (non-JSON lines are skipped while waiting for the reply).
16. `paged` (tools/list returns 2 tools on page 1 with `nextCursor`, 1 tool on page 2) → the `tools/list` detail contains `3 tools`
    and there are exactly 3 `schema:` rows.
17. `env-probe` run through the CLI's environment builder, with `PACKCHECK_SECRET_PROBE=leak` set in the parent's environment,
    → the tool description seen is `absent`. With `--env PACKCHECK_SECRET_PROBE=given` (through `minimal_env`) → `given`.
18. The probe sends `notifications/initialized` (no `id`) between the `initialize` reply and `tools/list`. The `ok` fake records
    the methods it received in order, and the test asserts `["initialize", "notifications/initialized", "tools/list"]`.

**Pure check functions (fast unit tests)**

19. `check_schema`: PASS for `{"type":"object","properties":{"a":{"type":"string"}},"required":["a"]}` and for
    `{"type":"object"}`. FAIL for `{"type":"objekt"}`, `{"type":"object","properties":{"a":{"type":"strng"}}}`,
    `{"type":"object","required":"a"}`, `{"type":"array"}` (root rule), `{}` (no root type), `None` and `[]`.
    (Note: `{"type":"object","propertys":{}}` is legal JSON Schema and must PASS. Unknown keywords are allowed.)
20. `check_description`: PASS for `"x"`, `"a"*1024` and `"é"*512` (1024 bytes). FAIL for `None`, `""`, `"a"*1025` and
    `"é"*513` (1026 bytes). The FAIL detail contains the byte count.
21. `read_scripts` / `pick_script`: no `[project.scripts]` → FAIL; one entry → PASS (chosen automatically);
    two entries with no name → FAIL whose detail lists both names; two entries with `--script` naming one → PASS;
    `--script` naming a missing entry → FAIL.

**CLI edges (fast)**

22. `mcp-pack-check does-not-exist` exits **2** with a message on stderr and nothing on stdout. A folder with no
    `pyproject.toml` (a pytest `tmp_path`) exits 2. `--env NOEQUALS` exits 2.
23. A folder whose `pyproject.toml` has `[project]` but no `[project.scripts]` exits **1**, with `entry-point` FAIL
    and every later row SKIP. No venv is created (test: monkeypatch `make_venv` to raise if called).
24. Install failure (monkeypatch `pip_install` to return exit code 1 and stderr `ERROR: boom`) → `install` FAIL whose
    detail contains `boom`, later rows SKIP, exit 1, and the temp dir is still deleted.
25. `--json` on the criterion 23 folder prints one parseable JSON object with keys `project`, `script`, `ok` (false) and `checks`,
    and `checks[0] == {"name": "entry-point", "status": "FAIL", "detail": <str>}`. Exit code 1.

**Docs**

26. `README.md` documents: what it checks (the 9 rows), CLI flags, exit codes, that **it runs the target project's
    code** (only point it at trusted projects), the minimal server environment, the folder-name mismatch, the mcp-compat
    credit (MIT, technique only), and a copy-paste CI step for other workflows:
    `python -m pip install ./projects/internal/mcp-pack-check-packaging && mcp-pack-check projects/internal/<proj>`.

## Task list for the builder

1. Remove `server.py` and `tests/test_server.py`. Edit `pyproject.toml`: dependencies `jsonschema>=4.18`, both
   scripts → `cli:main`, register the `slow` marker, fix `description` to a clean one-liner. Rewrite `AGENTS.md` for a CLI.
2. Write `checks.py` (pure functions) and its unit tests (criteria 19 to 21).
3. Write `tests/fakes/fake_server.py` and `probe.py` (reader threads, timeouts, pagination, EOF/exit handling, kill on
   timeout). Add the fast tests (criteria 10 to 18).
4. Write `install.py` and `cli.py` (orchestration, SKIP propagation, text table, `--json`, exit codes, env, cleanup) and
   `__main__.py`. Add the fast CLI tests (criteria 22 to 25).
5. Create the two fixture projects. Add the slow tests (criteria 5 to 7 and 9), locating notes-mcp as
   `Path(__file__).resolve().parents[2] / "notes-mcp"`. Fail (don't skip) if it's missing.
6. Run lint, compileall and the full suite. Check criterion 8 by hand. Write the README (criterion 26), and paste a real
   notes-mcp table from your run into it.

## Out of scope (don't ask for these)

- Calling tools (`tools/call`), resources, prompts or tool-call test suites; snapshot/baseline breaking-change diffs (mcp-compat features, later work).
- HTTP/SSE transports, `.mcpb` bundles, Node or non-Python servers, `uv` as installer.
- Protocol compliance testing beyond the handshake and tools/list; validating `outputSchema`.
- An MCP-server wrapper exposing the checker as a tool.
- Renaming the folder to `mcp-pack-check/`, or editing other projects' CI workflows to add the step (docs only).
- Sandboxing the target beyond the minimal environment (no containers or job objects).
- Duplicate tool-name detection and warnings about `serverInfo.version == ""`.
