# mcp-pack-check

A packaging smoke test for our Python MCP servers. `mcp-pack-check PROJECT_DIR` installs the project the way an
MCP client's user would: a **fresh temporary venv** and a **non-editable** `pip install PROJECT_DIR`. It then starts
the installed `[project.scripts]` command over stdio and checks the handshake, the tool metadata and clean shutdown.
It catches "the tests pass but the installed command is broken" (wrong entry point, a package missing from the
wheel, an undeclared dependency), which in-repo `python -m` tests miss.

Customer: **internal**. The technique comes from [davynaut/mcp-compat](https://github.com/davynaut/mcp-compat) (MIT).
Only the idea was taken; no code was copied.

> **Folder name:** the job asked for `projects/internal/mcp-pack-check/`, but the pipeline scaffolded
> `projects/internal/mcp-pack-check-packaging/` and its CI workflow
> (`.github/workflows/internal-mcp-pack-check-packaging.yml`) is path-filtered to this folder, so the tool lives here.
> The distribution is `mcp-pack-check-packaging` and the import package is `mcp_pack_check_packaging`.

> **Security:** this tool **runs the target project's code** (its build backend during `pip install`, and its
> server). Only point it at projects you trust.

## Install, test, run

```sh
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m ruff check .
python -m pytest -q                  # ~1-2 min; tests marked `slow` do real pip installs (needs PyPI access)
python -m pytest -q -m "not slow"    # fast subset, a few seconds, no network
mcp-pack-check ../notes-mcp          # also: mcp-pack-check-packaging ../notes-mcp, python -m mcp_pack_check_packaging ../notes-mcp
```

The install step needs network access to PyPI (pip downloads the build backend and the target's dependencies).
pip's normal cache is used, so repeat runs are faster.

## CLI

```
mcp-pack-check PROJECT_DIR [--script NAME] [--env KEY=VALUE]... [--json]
               [--timeout SECONDS] [--exit-timeout SECONDS] [--install-timeout SECONDS]
               [--protocol-version STR] [--keep-venv]
```

| Flag | Default | Meaning |
|---|---|---|
| `--script NAME` | - | which `[project.scripts]` entry to test when several are declared |
| `--env KEY=VALUE` | - | extra environment variable for the server (repeatable), e.g. an API key it needs to start |
| `--json` | off | print one JSON object `{"project", "script", "ok", "checks": [{"name","status","detail"}]}` instead of the table |
| `--timeout` | 20 | seconds to wait for each JSON-RPC reply |
| `--exit-timeout` | 10 | seconds the server gets to exit after its stdin closes |
| `--install-timeout` | 600 | seconds allowed for `pip install` |
| `--protocol-version` | `2025-06-18` | `protocolVersion` sent in `initialize`; whatever version the server returns is accepted |
| `--keep-venv` | off | keep the temporary venv for debugging and print its path on stderr |

**Exit codes:** `0` no FAIL rows (WARN/SKIP allowed), `1` at least one FAIL row, `2` usage error (missing folder,
no `pyproject.toml`, unparsable TOML, `--env` without `=`; a one-line message goes to stderr and no table is printed).

## What it checks

One row per check, in this order. The format is `STATUS  check  detail`, matched by
`^(PASS|FAIL|WARN|SKIP)  (\S+)\s+(.*)$`. Extra detail lines (stderr tails) are indented 6 spaces.

| # | Row | PASS when |
|---|---|---|
| 1 | `entry-point` | `[project.scripts]` has exactly one entry, or `--script` names one |
| 2 | `install` | a fresh venv is created and `pip install PROJECT_DIR` (non-editable) succeeds; on failure shows the last 20 lines of pip's stderr |
| 3 | `script-found` | the console script exists in the venv (`Scripts\NAME.exe` / `bin/NAME`); **never** looked up on PATH |
| 4 | `initialize` | the server answers `initialize`; on failure shows the reason, exit code and last 20 stderr lines |
| 5 | `tools/list` | `tools/list` answers (follows `nextCursor`, up to 20 pages); 0 tools is a WARN |
| 6 | `schema:<tool>` | `inputSchema` is valid JSON Schema (meta-schema of its `$schema`, default 2020-12) and its root `type` is `"object"` |
| 7 | `description:<tool>` | `description` is a non-empty string of at most 1024 UTF-8 bytes |
| 8 | `clean-exit` | after stdin closes, the server exits within `--exit-timeout` with code 0 and no `Traceback` on stderr (otherwise it is killed) |
| 9 | `stdout-clean` | every non-blank line the server wrote to stdout is a JSON object (no `print()` pollution) |

When a row fails, rows that depend on it are `SKIP` (`skipped: <row> failed`). `clean-exit` and `stdout-clean` still
run when `initialize` or `tools/list` fails, so a crashed server reports its real exit code.
The client sends `notifications/initialized` between `initialize` and `tools/list`.

**Server environment:** the server gets a minimal environment: only `PATH`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`,
`TEMP`, `TMP`, `TMPDIR`, `HOME`, `USERPROFILE` and `LANG` (whichever exist), plus `PYTHONIOENCODING=utf-8`, plus each
`--env`. Your other variables (tokens, keys) are not passed. pip runs with your normal environment (proxies,
cache) and `PIP_DISABLE_PIP_VERSION_CHECK=1`. The temp venv (`mcp-pack-check-*` under the system temp dir) is always
deleted, even after failures, unless you pass `--keep-venv`.

### Real run on notes-mcp (Windows, 2026-12-26)

```
PASS  entry-point               notes-mcp = notes_mcp.server:main
PASS  install                   pip install notes-mcp in 24.9s
PASS  script-found              C:\Users\...\Temp\mcp-pack-check-jq0gmeva\venv\Scripts\notes-mcp.exe
PASS  initialize                protocol 2025-06-18, server notes-mcp
PASS  tools/list                3 tools
PASS  schema:list_notes         valid JSON Schema, object root
PASS  schema:read_note          valid JSON Schema, object root
PASS  schema:search_notes       valid JSON Schema, object root
PASS  description:list_notes    246 bytes
PASS  description:read_note     185 bytes
PASS  description:search_notes  324 bytes
PASS  clean-exit                exit code 0 in 0.12s after stdin closed
PASS  stdout-clean              2 JSON-RPC lines
RESULT: PASS (13 passed, 0 failed, 0 warned, 0 skipped)
```

### The broken-entry-point fixture (what this tool exists to catch)

```
PASS  entry-point   packcheck-broken-entry = packcheck_broken_entry.server:mian
PASS  install       pip install broken_entry in 10.8s
PASS  script-found  C:\Users\...\venv\Scripts\packcheck-broken-entry.exe
FAIL  initialize    server closed stdout before replying to initialize (process exited, exit code 1)
      stderr tail:
      ...
      ImportError: cannot import name 'mian' from 'packcheck_broken_entry.server' (...)
SKIP  tools/list    skipped: initialize failed
FAIL  clean-exit    exit code 1
      ...
PASS  stdout-clean  0 JSON-RPC lines
RESULT: FAIL (4 passed, 2 failed, 0 warned, 1 skipped)
```

## Use it in another project's CI

Add this step after `pytest` in another project's workflow (run from the repository root):

```yaml
      - name: Packaging smoke test
        working-directory: .
        run: python -m pip install ./projects/internal/mcp-pack-check-packaging && mcp-pack-check projects/internal/<proj>
```

Add `--env KEY=VALUE` for servers that need a variable just to start.

## Test and review results (2026-12-26)

These are from Herald's final run after the last README edit, on Windows 11 with Python 3.14.0 and PyPI access:

| Command | Result |
|---|---|
| `python -m ruff check .` | All checks passed |
| `python -m pytest -q` (worktree `.venv`) | **63 passed** in 82 s |
| `python -m pytest -q` (clean copy outside the repo, new venv, `pip install -e ".[dev]"`) | **63 passed** in 83 s |
| `python -m pytest -q -m "not slow"` | 58 passed, 5 deselected in 10 s |
| `mcp-pack-check ../notes-mcp` | 13 PASS rows, `RESULT: PASS`, exit 0 |

Tests per file: `test_checks.py` 23, `test_probe.py` 13, `test_cli.py` 12, `test_acceptance.py` 11 (added by
Sentinel), `test_slow.py` 4. The 5 `slow` tests (4 in `test_slow.py` and 1 in `test_acceptance.py`) pip-install
notes-mcp and the two fixtures. GATES.md says 52 passed because it ran before Sentinel added `test_acceptance.py`.

**TESTS.md (Sentinel):** all 26 spec criteria PASS. Criterion 8 (the tool leaves no `build/`, `dist/` or
`*.egg-info` in the target folders) was checked by hand. Sentinel also planted 8 bugs to check that the tests catch
them. At first, a PATH fallback in `script-found` and a dropped Traceback-in-stderr check went uncaught. Sentinel
added tests for both, and now all 8 are caught. A planted bug that removes `server.kill()` is caught only as a hang
(see the second item in the list below).

**REVIEW.md (Sentinel):** no bug on spec-covered or ordinary input. Six items were left for later. These are the
known limitations:

- A tool whose `inputSchema` has a non-string `$schema` (for example `{"$schema": 5, "type": "object"}`) crashes the
  CLI with an `AttributeError` traceback instead of a FAIL row (`checks.py:84`). The server is still killed. I
  reproduced this.
- If a server spawns a grandchild that keeps stdout open after the kill, the checker can hang on Windows instead
  of timing out (`probe.py:146-154`). No current target does this.
- A reply whose `id` comes back as a string (`"1"`) is ignored, so that request times out.
- A tool name containing whitespace gives a `schema:<name>` row that doesn't match the row regex.
- setuptools targets can leave `build/` or `*.egg-info` in the source folder, because pip builds in-tree. hatchling
  targets such as notes-mcp aren't affected.
- When the 20-page `tools/list` cap is hit, any remaining pages are dropped without a WARN.

## Layout

| Path | What |
|---|---|
| `src/mcp_pack_check_packaging/checks.py` | pure checks: `read_scripts`, `pick_script`, `check_schema`, `check_description`, `minimal_env` |
| `src/mcp_pack_check_packaging/probe.py` | `probe(cmd, env, timeout, exit_timeout, protocol_version)`: raw JSON-RPC stdio client with reader threads and hard timeouts; works on any command |
| `src/mcp_pack_check_packaging/install.py` | `make_venv`, `pip_install`, `script_path` |
| `src/mcp_pack_check_packaging/cli.py` | argparse, orchestration, SKIP propagation, table/JSON output, temp cleanup |
| `tests/fakes/fake_server.py` | stdlib fake server driven by a mode argument (`ok`, `crash-at-start`, `hang-on-eof`, `paged`, ...) |
| `tests/fixtures/broken_entry`, `tests/fixtures/bad_schema` | real installable projects that must FAIL |

Out of scope for v1: calling tools, resources/prompts, HTTP/SSE transports, snapshot diffs, `outputSchema` checks.
