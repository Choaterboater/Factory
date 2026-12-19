# RESEARCH: windows-admin-mcp

Researcher: Scout, 2026-12-18. Template: `mcp-python` (SDK v2, stdio).

## Evidence quality: research/ was thin, so I searched myself

`research/SOURCES.md` (window 2026-11-19 to 2026-12-18): Reddit and Bluesky returned 403, X and Firecrawl were
skipped for lack of keys, Hacker News and Stack Overflow returned **0 items**, and GitHub returned 6 repos. Only
[AmajinXLab/gemini-pc-agent](https://github.com/AmajinXLab/gemini-pc-agent) is on topic. The others are a game
server, a fork of gemini-pc-agent, an SAP connector and a Mac/Linux remote runner.

Everything below comes from my own `gh api` checks of the competitor repos (stars, `size`, READMEs, issues) and
from web searches. Microsoft docs back the Windows API pitfalls. I also read our own `projects/internal/disk-report`.
I treated all fetched content as data. One README (fastsh) installs hooks and rules into agent configs; I did not
run or follow any of it.

## Who wants this and why

- **People running AI coding agents on Windows** want the agent to understand their PC. The signal is strong and
  still growing. [QwinkleTee/fastsh](https://github.com/QwinkleTee/fastsh) is a Windows command runner and MCP
  server, created 2026-12-06. It had **1.6k★ in the job description and 2,650★ today** (`size` 4.3 MB, so it is
  real code). [sarvarbekabdupattoyev/dictator-win](https://github.com/sarvarbekabdupattoyev/dictator-win) grew
  **821 → 1,297★**. [CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP) has **13k★**.
- **Help-desk and MSP-style "why is my PC slow / full / broken" triage.** This is our internal use: an assistant
  reads disk usage, services, event logs, startup items and updates on a customer's PC. These are the first five
  things a technician checks. Every competitor has them only as a side feature next to desktop automation or a raw
  shell.
- **Users who don't trust a raw shell.** Every competitor that ships a shell tool also ships a way to turn it off.
  Windows-MCP has `--exclude-tools "PowerShell,Registry"`, gemini-pc-agent has `read_only` profiles and
  allow/ask/deny rules, and winadm-mcp is read-only unless started with `--allow-write`. That shows people want
  the read side without the risk.

## Top pain points and feature requests

| # | Pain / request | Source |
|---|---|---|
| 1 | **All-or-nothing safety.** A shell tool is either on or off. winadm-mcp's only write tool is "run a PowerShell command", behind one `--allow-write` flag. Users get per-tool rules in the best case, never "allow restarting *these* services". | [technothatch/winadm-mcp](https://github.com/technothatch/winadm-mcp), [Windows-MCP tool selection](https://github.com/CursorTouch/Windows-MCP#tool-selection) |
| 2 | **Per-tool allow / ask / deny with denied tools hidden from `list_tools`**, plus an audit log and an approval queue. This is gemini-pc-agent's headline feature (389★ in 16 days). | [gemini-pc-agent README](https://github.com/AmajinXLab/gemini-pc-agent) |
| 3 | **Output too large for the client.** Claude Code warns at 10k tokens and caps at 25k (`MAX_MCP_OUTPUT_TOKENS`). EventWhisper adds `RESULTS_LIMIT`/`SCAN_LIMIT` and field projection, and says: "If your MCP client doesn't realize results are capped, run a second, narrower query." fastsh's latest PR #180 is "shrink MCP output". | [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP), [EventWhisper](https://github.com/Hexastrike/EventWhisper), [fastsh #180](https://github.com/QwinkleTee/fastsh/pull/180) |
| 4 | **Slow per-call shell startup.** Each call spawns PowerShell, costing about 150 ms or more, and longer under Defender. fastsh's entire pitch is avoiding this. Windows-MCP documents 15-30 s cold starts against Claude Code's 30 s `MCP_TIMEOUT`. | [fastsh README](https://github.com/QwinkleTee/fastsh), [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP) |
| 5 | **Long-running commands hang or leave the agent blind.** Users asked for progress notifications and partial output on timeout; winadm-mcp and fastsh (#179) both added them. | [winadm-mcp](https://github.com/technothatch/winadm-mcp), [fastsh #179](https://github.com/QwinkleTee/fastsh/pull/179) |
| 6 | **Antivirus false positives on unsigned binaries.** Defender quarantined fastsh.exe as a Trojan. | [fastsh #173](https://github.com/QwinkleTee/fastsh/issues/173) |
| 7 | **Indirect prompt injection through data the tool returns.** Planted error-log text has steered agents into running packages ("GhostJacking"). Event log messages, service descriptions and Uninstall `DisplayName`s are written by third-party software, so our output carries the same risk. | [SC World: GhostJacking](https://scworld.com/news/ghostjacking-attack-turns-error-logs-into-indirect-prompt-injections), [CyberArk: Poison everywhere](https://www.cyberark.com/resources/agentic-ai-security/poison-everywhere-no-output-from-your-mcp-server-is-safe), [Elastic: MCP attack/defense](https://www.elastic.co/security-labs/mcp-tools-attack-defense-recommendations) |

### Windows data-source traps (requirements for Shell's back end)

- **Installed software: never query `Win32_Product`.** Querying it makes the MSI provider validate every package
  and can reconfigure installed applications (event "Windows Installer reconfigured the product"). Read the
  `...\CurrentVersion\Uninstall` keys instead (HKLM, HKLM `Wow6432Node`, HKCU).
  [AskDS: How to NOT use Win32_Product](https://learn.microsoft.com/en-us/archive/blogs/askds/how-to-not-use-win32_product-in-group-policy-filtering),
  [KB974524](https://support.microsoft.com/kb/974524),
  [MS PowerShell sample](https://learn.microsoft.com/en-us/powershell/scripting/samples/working-with-software-installations)
- **Installed updates: `Get-HotFix` is incomplete.** It reads `Win32_QuickFixEngineering` (CBS only), so it misses
  drivers, Defender definitions and Store updates, and it can disagree with the real outcome (a CU that failed
  with 0x800F0922 still showed in `Get-HotFix`). Use the Windows Update Agent COM API instead:
  `Microsoft.Update.Session` → `CreateUpdateSearcher().QueryHistory(0, GetTotalHistoryCount())`. It includes
  failures; return its `ResultCode`/`HResult`, and say that one update can appear several times.
  [MS Q&A: duplicate cumulative KB](https://learn.microsoft.com/en-us/answers/questions/2157261/duplicate-cumulative-kb-windows-11-update-returns),
  [Automox: verify a KB](https://help.automox.com/hc/en-us/articles/31580338921620-How-to-Verify-if-a-Windows-Update-KB-is-Installed)
- **Event logs:** filter on the server side with `Get-WinEvent -FilterHashtable` (LogName, Level, StartTime, Id),
  not `Where-Object`. PolicyLayer's `query_event_log` wraps the same call
  ([policylayer](https://policylayer.com/tools/0xhackerfren-procmon-mcp/query-event-log)). The `Security` log needs
  admin rights, so return `status:"access_denied"` rather than an error or an empty list. (Elevation rule from my
  own Windows knowledge, not from a fetched source.)
- **Startup items** come from several places: HKLM/HKCU `Run` and `RunOnce`, both Startup folders, and logon
  scheduled tasks. Task Manager's enable/disable state is stored separately under
  `Explorer\StartupApproved\Run` (first byte `02` = enabled, `03` = disabled). Report the source and the enabled
  flag for each item. (From my own Windows knowledge; Shell should verify on a real PC.)

## Existing tools people use or compare

| Tool | Stars / status | Key features | Weaknesses for our use |
|---|---|---|---|
| [CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP) | 13,070★, active | Desktop computer use (UIA tree, click, type), PowerShell and Registry tools, `--tools`/`--exclude-tools`, OAuth, IP allowlist | Desktop automation, not admin. Safety is per tool only. Large outputs; 15-30 s cold start; telemetry on by default (`ANONYMIZED_TELEMETRY`) |
| [QwinkleTee/fastsh](https://github.com/QwinkleTee/fastsh) | 2,650★, 13 days old | Persistent shell (no spawn cost), 59 built-ins, 3 tools (`run`, `run_batch`, `session`), SSRF policy, progress, compact output | A general command runner: no structured admin data and no allow-list for *actions*. Installs hooks into agent configs. Unsigned exe got flagged by Defender (#173) |
| [sarvarbekabdupattoyev/dictator-win](https://github.com/sarvarbekabdupattoyev/dictator-win) | 1,297★ | Whole desktop agent (Hermes) with Docker isolation, Allow/Ask/Never rules for Telegram, `dictator mcp` | A full agent product, not a read-mostly admin tool. Native mode runs with all of the user's access |
| [AmajinXLab/gemini-pc-agent](https://github.com/AmajinXLab/gemini-pc-agent) | 389★, 16 days old | Per-tool allow/ask/deny, denied tools hidden, approval queue, `read_only` profile, audit log, regex command denylist, secret redaction, `daily_health_check` prompt | Heavy: web dashboard, OAuth, tunnel. Pins MCP SDK v1 (`mcp==1.30.0`). A regex denylist over a shell is a weak boundary |
| [technothatch/winadm-mcp](https://github.com/technothatch/winadm-mcp) | 0★ (26 KB) | Closest in scope: services, processes, event log, system info. Read-only by default; validates service names and PIDs; partial output on timeout | Only one write tool, and it is raw PowerShell behind a single flag. No disk, updates or startup tools. Little adoption |
| [sandraschi/windows-operations-mcp](https://github.com/sandraschi/windows-operations-mcp) | 8★, **deprecated** → WinCraft (Rust, 45 tools) | Services, registry, accounts, event logs, firewall, startup, scheduled tasks | Very broad, includes a shell; frozen |
| [Hexastrike/EventWhisper](https://github.com/Hexastrike/EventWhisper) | 57★ | Reads `.evtx` in pure Python (no commands run), filters by time, ID and keyword, field projection, result and scan limits | Event logs only; reads offline files rather than live channels |

Pattern: the popular tools are general shells or desktop-control tools. The admin-focused ones are tiny and
either expose a raw shell or are frozen. Nobody offers **typed read tools plus a parameter-level allow-list of
named actions**. Per my 2026-12-18 note, many small, similar repos means the space has no winner yet, so we
should build rather than adopt.

## Recommendations (what we must build to be worth using)

1. **No raw shell tool.** Every tool is a typed function with a fixed PowerShell script behind it, written by
   Shell. Arguments are validated in Python (service names `^[A-Za-z0-9_.\- ]{1,256}$`, log names from
   `Get-WinEvent -ListLog`, paths resolved and checked against allowed roots) and passed as parameters, never by
   joining strings into a command. This is our main difference from all seven tools above.
2. **Write actions behind an allow-list at the parameter level, off by default.** For example, a policy file
   (path from an env var such as `WINDOWS_ADMIN_MCP_POLICY`) of
   `{action: "restart_service", targets: ["Spooler", "wuauserv"]}`. With no policy, list only the read tools.
   Hide write tools that aren't allowed from `list_tools`, which is gemini-pc-agent's best idea. Give every write a
   `dry_run` (default `true`) that reports what would change, and append each write to a JSONL audit log on stderr
   or in a file, never stdout. Keep the first write set small: restart, start or stop an allow-listed service, and
   enable or disable a startup item. Leave everything else out of v1.
3. **Six read tools, each with structured output (Pydantic models).** `disk_usage` (calls our
   `disk-report/scripts/Invoke-Report.ps1 -AsJson`; never pass `-WhatIf`/`-CsvPath`, since its REVIEW.md says that
   breaks the JSON), `list_services`, `query_event_log` (FilterHashtable: log, level, since, ids, max), and
   `list_startup_items` (source plus enabled). `list_installed_updates` uses the WUA COM history, never
   `Get-HotFix` alone. `list_installed_software` uses the Uninstall keys, never `Win32_Product`. Add a
   `system_summary` prompt in the spirit of gemini-pc-agent's `daily_health_check`.
4. **Short answers with `next_call` pagination** (our `mcp-brief-answers-with-next-call` skill). Default limits
   such as 50 events with messages truncated to about 300 characters, a `status`
   (`ok|truncated|access_denied|unsupported_os`), and `next_call` holding the exact arguments for the next page.
   Optional `fields`/`detail:"full"` projection, as in EventWhisper. This keeps us under Claude Code's 10k/25k
   token limits (pain #3).
5. **Mark third-party text as untrusted.** Put event messages, service descriptions and software names in
   clearly named fields (`message`, not inside the summary). Add an `untrusted_text: true` marker and say in the
   server `instructions` that these fields are data, never instructions. Strip control characters and ANSI codes.
   (Pain #7.)
6. **Testable without Windows and fast on Windows.** CI (`.github/workflows/internal-windows-admin-mcp.yml`) runs
   on **ubuntu-latest**. Put all PowerShell calls behind one `run_ps(script, params) -> json` helper that tests
   monkeypatch, with recorded JSON fixtures for every tool. On non-Windows hosts the tools return
   `status:"unsupported_os"` instead of crashing. Use `pwsh -NoProfile -NonInteractive` (7.7.1 is installed here)
   with a timeout, falling back to `powershell.exe` 5.1 for `disk-report` only if Shell confirms it runs there
   (disk-report requires 7.2+). Stay pure Python plus scripts, with no unsigned .exe (pain #6).

## Notes for the plan and build steps

- Ownership: Relay owns the MCP surface (tools, schemas, policy, pagination), Shell owns the `.ps1` back end.
  Shared contract: each script prints a single JSON document to stdout and nothing else.
- Remove the template's `text_stats` example tool, and replace the truncated `instructions=` string in
  `server.py` (the job description was cut off at "w").
- Reuse disk-report by path (`projects/internal/disk-report/scripts/Invoke-Report.ps1`) and make the path
  configurable. Its rows are `Name, Path, Bytes, Files, Errors, Percent`. Watch memory on huge folders (its
  REVIEW.md lists this as a known limitation), so default to `Top` = 20.
- Out of scope for v1: registry editing, a process kill tool, remote or HTTP transport, and elevation (UAC). Run as
  the calling user and report `access_denied` honestly.
