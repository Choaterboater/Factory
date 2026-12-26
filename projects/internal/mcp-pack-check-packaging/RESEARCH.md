# RESEARCH: `mcp-pack-check`, a packaging smoke test for our Python MCP servers

Scout, 2026-12-26. The research inputs were thin: `research/SOURCES.md` shows 0 items from HN, GitHub and
Stack Overflow, 403s from Reddit and Bluesky, and X and Firecrawl skipped. This is the sixth empty run caused by
generic query wording ("mcp pack check packaging smoke test"). So the evidence below comes from
(a) **running the proposed check by hand** on `projects/internal/notes-mcp` and on SDK objects, and
(b) a few targeted web searches plus `gh api` reads of the source repo. Every claim from outside this repo has a link.

## 1. Who wants this and why

- **Us (Relay, plus every future `mcp-python` template project).** Our CI runs `pip install -e ".[dev]"` and then
  `pytest` in the source tree. Nothing ever installs the project the way an MCP client does: a non-editable
  install into a clean environment, then launching the `[project.scripts]` command over stdio. In-repo tests
  call `python -m pkg.server` (notes-mcp `tests/test_acceptance.py:243`), not the installed console script. So a
  wrong `[project.scripts]` target, a missing wheel package, or a missing runtime dependency all pass CI.
- **The wider ecosystem has the same gap, and it bites people after release:**
  - The SDK v2 rename (`mcp.server.fastmcp` → `mcp.server.mcpserver`) broke servers whose `mcp` dependency was
    unpinned. A fresh install pulls 2.x and the import fails, while a developer's old venv keeps working
    ([Zuplo error page](https://zuplo.com/learn/mcp/errors/no-module-named-mcp-server-fastmcp),
    [Lean Zulip PSA on FastMCP breakage](https://leanprover-community.github.io/archive/stream/219941-Machine-Learning-for-Theorem-Proving/topic/PSA.3A.20Lean.20MCP.20tools.20breakage.20with.20FastMCP.html)).
    A fresh-venv install is exactly what catches this.
  - "Works in the terminal, fails in the client" threads are common
    ([Cursor forum](https://forum.cursor.com/t/custom-mcp-server-fails-to-load-on-macos-despite-running-successfully-in-terminal/129208),
    [Medium: dev vs deployed](https://medium.com/@paul.d.short/mpc-server-mcp-dev-vs-deployed-d4a892397d2c),
    [uvx dependency pin fix, unity-mcp #398](https://github.com/CoplayDev/unity-mcp/pull/398)).
  - Any non-JSON byte on stdout breaks the client's JSON-RPC parser
    ([MCP Inspector CLI docs](https://modelcontextprotocol.io/docs/tools/inspector/cli)). Our AGENTS.md rule 4
    exists because of this.
- **Source technique:** [davynaut/mcp-compat](https://github.com/davynaut/mcp-compat) (MIT, checked through `gh api`,
  185★, created 2026-12-25, real code, tests and a dist, so not a farm). It does the same "install, start, negotiate,
  list tools" check, but for **`.mcpb` bundles, in Node 22**. It doesn't handle a Python project folder or pip. We take
  the technique only.

## 2. Pain points and feature requests (with evidence)

| # | Pain | Evidence |
|---|---|---|
| P1 | The installed command is broken even though the tests pass (bad entry point, missing package in the wheel, unpinned dependency drift) | [Zuplo fastmcp error](https://zuplo.com/learn/mcp/errors/no-module-named-mcp-server-fastmcp), [unity-mcp #398](https://github.com/CoplayDev/unity-mcp/pull/398), notes-mcp tests use `-m`, not the script (local) |
| P2 | Long tool descriptions are **silently truncated** by clients. Claude Code caps descriptions and server instructions at 2 KB (2048 UTF-16 units, marked `… [truncated]`), and `/mcp` still shows the full text | [claudeissues #39106](https://claudeissues.com/issue/39106-docs-mcp-docs-do-not-mention-the-2kb-cap-on-tool-descriptions-and-server-instruc), [#81268](https://claudeissues.com/issue/81268-mcp-truncation-at-2048-chars-is-invisible-tool-description-leaves-no-log-mcp-sho), [#41593](https://claudeissues.com/issue/41593-mcp-tool-descriptions-truncated-at-2kb-breaks-code-execution-tools), [Cursor/Notion truncation](https://forum.cursor.com/t/notion-mcp-tools-descriptions-incomplete-truncated-in-cursor-causing-function-malfunctions/147465). Our 1 KB budget leaves 2× headroom under the strictest known cap |
| P3 | Invalid `inputSchema`. The spec says a schema without `$schema` **is JSON Schema 2020-12** and must be valid under it. `inputSchema` must not be null, and its root must be an object schema | [SEP-1613](https://modelcontextprotocol.io/community/seps/1613-establish-json-schema-2020-12-as-default-dialect-f), [SEP-2106](https://modelcontextprotocol.io/seps/2106-json-schema-2020-12), [MS MCP guide: schema and errors](https://microsoft.github.io/mcp-azure-security-guide/adoption/build/schema-and-errors/) |
| P4 | stdout pollution and hangs at startup: a crash prints a traceback and the client just waits | [Inspector CLI docs](https://modelcontextprotocol.io/docs/tools/inspector/cli), AGENTS.md rule 4 |
| P5 | The server doesn't exit when the client goes away (stdin closed), which leaves orphan processes | Job requirement; notes-mcp AC18 covers `-m` only |
| P6 | People want a CI-friendly result: exit codes and a table, not a GUI | [Inspector CLI recipes (`--format json \| jq -e`)](https://modelcontextprotocol.io/docs/draft/tools/inspector/recipes.md), mcp-compat's Action table |

## 3. Existing tools and how they compare

| Tool | What it does well | Why it doesn't cover our job |
|---|---|---|
| [MCP Inspector `--cli`](https://modelcontextprotocol.io/docs/tools/inspector/cli) (official, Node) | `--method tools/list` against any stdio command, JSON output, documented exit codes | Needs Node/npx. Doesn't install anything (you give it a command that already works). No schema meta-validation and no description budget |
| [davynaut/mcp-compat](https://github.com/davynaut/mcp-compat) (MIT, Node 22) | Static and `--run` checks, required tools, tool-call suites, snapshot/baseline breaking-change diff, HTML/JUnit/badge, a 3-OS Action | Only `.mcpb` bundles or `manifest.json` folders. No pip, no `[project.scripts]`. Node dependency |
| [Janix-ai/mcp-validator](https://github.com/Janix-ai/mcp-validator) (Python) | Protocol compliance across versions 2024-11-05 → 2025-06-18, stdio and HTTP, OAuth | Tests a command you hand it; no clean install. Compliance-heavy and slow; not a 3-check gate |
| [mcp-test-harness](https://github.com/vaquarkhan/mcp-test-harness), [Arbiter](https://github.com/fbratten/arbiter), [mcp-tester (Rust)](https://docs.rs/crate/mcp-tester/0.7.0) | General server testing and compliance | Same gap: none of them builds and installs the project in a clean venv first. Maintenance status unverified |
| `twine check`, `check-wheel-contents` | Wheel metadata and contents | Know nothing about MCP or about starting the script |

**The gap:** none of these goes **"pip install this folder into a fresh venv → run its declared console script →
MCP handshake"** for Python. That is the reason to build ours. The schema and description checks are small add-ons.

## 4. Measured locally (do not re-derive)

The full check was done by hand on notes-mcp in a fresh `venv` (Windows, Python 3.14, mcp 2.4.1):

- `venv.create(with_pip=True)` took **5.8 s**. `pip install <folder>` (non-editable, hatchling) took **24.5 s**, network-bound.
  Expect about 30 s per project. The test suite does 3 installs (notes-mcp plus 2 fixtures), so set per-test timeouts of ≥ 180 s.
  `uv` 0.11.8 is on this machine and would be much faster, but don't depend on it (CI is plain `ubuntu-latest`).
- The pip "new release" notice goes to stderr. Set `PIP_DISABLE_PIP_VERSION_CHECK=1` to keep the log clean.
- The console script is at `<venv>/Scripts/notes-mcp.exe` on Windows and `<venv>/bin/notes-mcp` on POSIX.
- notes-mcp **starts and lists tools without `NOTES_DIR`** (it reads the variable per call). Other servers may need
  env vars just to start, so provide `--env KEY=VALUE`.
- Handshake: `initialize` (I sent `2025-06-18`, and it echoed that back), then `notifications/initialized`, then `tools/list`. It returned 3 tools.
  Description sizes in UTF-8 bytes were 246, 185 and 324, all under 1 KB. Schemas have no `$schema` key, so validate as 2020-12.
  `serverInfo.version` is `""`, a candidate *warning* but not a failure.
- Closing stdin made it **exit 0 in 0.12 s** with empty stderr. **notes-mcp passes all three checks today**, so the
  must-pass target is realistic.
- SDK v2's `types.LATEST_PROTOCOL_VERSION` is **`2026-07-28`**. Send the newest version and accept any version the server returns.
  Fail only on a JSON-RPC error.
- `jsonschema` 4.26 is **already a transitive dependency of `mcp>=2.3`**, so no new dependency is needed (list it explicitly anyway).
- `Draft202012Validator.check_schema`: `{"type":"objekt"}` → fail, nested `{"type":"strng"}` → fail,
  `{"required":"a"}` → fail. But **`{"type":"object","propertys":{}}` passes**, because unknown keywords are legal.
  The meta-schema also doesn't require `type: object` at the root, so add that MCP rule as its own check.
- `mcp.types.Tool(name="x", input_schema={"type":"objekt"})` is **accepted by the SDK** (it doesn't validate
  the schema; the field is `input_schema` in Python and `inputSchema` on the wire). So the invalid-schema fixture can
  use the low-level `mcp.server.lowlevel.Server` with a `list_tools` handler returning that Tool. It can't use
  `@mcp.tool()`, which generates a valid schema from annotations.

## 5. Recommendations (what we must build to be worth using)

1. **Install it exactly like a user does.** Use a fresh temp venv (stdlib `venv`; optionally `uv` if found and
   `--installer uv` is given) and a **non-editable** `pip install <folder>`. Read `[project.scripts]` with `tomllib`.
   With several scripts, take a `--script NAME` option, or fail with the list. Find the script in the venv's
   scripts dir (`sysconfig.get_path("scripts", vars={"base": venv, "platbase": venv})` or `Scripts`/`bin`) and
   **never** fall back to PATH. That fallback would mask the very bug we are catching. Report pip's stderr tail on install failure.
2. **Use a raw JSON-RPC stdio client with hard timeouts, not the SDK client.** Read stdout through a reader thread (on Windows
   you can't `select` on pipes) with a per-step timeout (default 20 s). On timeout or early exit, kill the process and
   report the **exit code and the last ~20 stderr lines** (that's where the broken-entry-point `ImportError`/`AttributeError`
   shows up). Any non-JSON stdout line is its own failure ("stdout pollution"). The SDK client would hide all of this.
3. **Checks and output** (one row each in a pass/fail table on stdout, since this is a CLI and not stdio MCP; exit 1 on any FAIL, exit 2 on usage errors):
   `install`, `entry-point found`, `initialize`, `tools/list`, `schema:<tool>` (2020-12 meta-schema **plus** root
   `type == "object"` **plus** not null), `description:<tool>` (present, **≤ 1024 UTF-8 bytes**, and report the size),
   `clean exit` (exits within 10 s after stdin closes, **code 0**, no `Traceback` in stderr). Add `--json` for machine output.
   An empty tool list should be a WARN, not a FAIL.
4. **Fixtures as real installable projects under `tests/fixtures/`**:
   `broken_entry/` (`[project.scripts]` points at `pkg.server:mian`; it installs fine and crashes at start, so it
   must fail at `initialize` with the stderr shown, without hanging) and `bad_schema/` (low-level `Server`
   with `{"type":"objekt"}`, so it must fail `schema:` while every other row passes). Also add unit tests for the pure
   functions (schema check, description check, scripts lookup) that run without installing, so most of the suite stays fast.
   Mark the 3 install tests (`notes-mcp` pass, 2 fixtures fail) `slow` and still run them in CI.
5. **Treat the target as untrusted-ish.** `--run` in mcp-compat is opt-in because it executes the server
   ([guide](https://github.com/davynaut/mcp-compat/blob/v0.4.0/docs/guide.md)). Ours always runs it, so say so in the
   README. Pass only a minimal environment (PATH, SYSTEMROOT/TEMP on Windows, plus explicit `--env`) and no secrets. Always
   delete the temp venv (`--keep-venv` for debugging).
6. **Wire it into our CI pattern.** Document a one-line step that other `internal-*.yml` workflows (notes-mcp first)
   can add after `pytest`: `python -m mcp_pack_check <project>`. Leave snapshot/baseline diffing and tool-call
   suites (mcp-compat features) as explicit later work, not v1.

## Notes for the plan and build steps

- **Folder mismatch:** the job says `projects/internal/mcp-pack-check/`, but the pipeline scaffolded
  `projects/internal/mcp-pack-check-packaging/`, and the untracked CI workflow
  `.github/workflows/internal-mcp-pack-check-packaging.yml` is path-filtered to it. Build **here** (cwd) unless
  told otherwise, and say so in the README.
- **Template mismatch:** the scaffold is an `mcp-python` *server* (`server.py`, `mcp-pack-check-packaging` script),
  but the job is a **CLI**. Replace or retarget the entry point (for example `mcp-pack-check = mcp_pack_check_packaging.cli:main`).
  An optional thin MCP tool wrapper is fine but not required. Since this is a CLI, printing the table to stdout is
  correct here; AGENTS.md rule 4 applies only to stdio servers.
- notes-mcp is committed on `main` (620e000, #22), so it is available in the build worktree.
- `gh` is unauthenticated here (rate limit 60/h). The ship step should check `gh auth status` first.
