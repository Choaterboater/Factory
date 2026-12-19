PASS

# REVIEW: windows-admin-mcp (Sentinel, 2026-12-18)

I read SPEC.md and compared it line by line with every file in `src/windows_admin_mcp/` and `scripts/ps/`. TESTS.md
(PASS, 96 tests, all 33 AC, 12 of 12 planted bugs caught) already covers the criteria, so this review looks at what
those tests can't reach: the PowerShell scripts' error paths, live calls with arguments the tests don't use, and
cleanup after a timeout. No code was changed.

## Problems that fail the review

None.

## What I checked

- **Contract F1** (`backend.py:70-144`): argv is exact, params go only on stdin, `NO_COLOR=1`, the last non-empty line
  is parsed, the status mapping matches the table, and the client never sees an exception. On timeout the process tree
  is killed with `taskkill /T`. Live: after a real 120 s `disk_usage` timeout, no orphan `pwsh` was left.
- **`_common.ps1`**: every preference the spec asks for is set. `Invoke-Main` turns uncaught errors into an
  `error`/`access_denied` envelope, so a script never ends with a stack trace and no JSON.
- **F2** (`server.py:107-178`, `disk_usage.ps1`): checks UNC, then absolute, then isdir, then realpath, then
  whole-component, case-insensitive roots. It calls `Get-DiskUsage` once without `-Top`, and `total_bytes` is summed
  over all rows. The missing module gives `unavailable`.
- **F3**: services are filtered, case-folded and sorted in Python, as specified. In events, `-ListLog` probes first
  (access_denied / not_found), the level map gives information→0,4, `NoMatchingEventsFound` gives ok with `[]`,
  `until` is pinned and carried through `next_call`, and `max_events = offset+limit+1`. Live calls returned sane
  results for the default call, Application/warning/full, `Microsoft-Windows-PowerShell/Operational` (a slash in the
  name) and `levels=[]`.
- **F4**: the startup source table matches the spec exactly (including `Run32` and `StartUp`), the first-byte
  even/odd rule is right, and a source that can't be read is added to `skipped_sources`. Updates use WUA
  `QueryHistory` (never `Get-HotFix` or `Win32_Product`), and the ResultCode/operation maps and both filters are right.
  Live: 48 startup items with `skipped_sources=[]`; the failed-updates filter returns KB ids.
- **F5**: the policy fails closed. Write tools are registered only per allowed action. Checks run in order: regex,
  then policy (services case-insensitive, item ids exact), then script. Every call is audited, including
  invalid-argument and denied calls (`server.py:354-402`). The disable bytes are `03 00 00 00` plus
  `ToFileTimeUtc`, the enable bytes are `02` plus 11 zeros, the value is `REG_BINARY`, and there is no `-Force` on
  service cmdlets.
- **F6**: `paged_result` re-computes status and `next_call` after dropping items for the budget, and always keeps at
  least 1 item. `clean` matches the hand-checked values.
- Gate suite re-run: see the end of this file.

## Later

1. **`disk_usage` on a large folder runs into the 120 s limit (a gap in the spec, not a code bug).** Live:
   `disk_usage(path="C:/Users", top=3)` returned `status:"timeout"` after 120 s. The result is clean and the process
   tree was killed. But `system_summary` step 1 asks for the system drive root, which is larger still, so the
   flagship prompt will usually start with a timeout on a real PC. disk-report walks every file (8 s for one
   Documents folder here). Options for Atlas: raise the disk time-out, or change the prompt to a smaller folder such
   as `%USERPROFILE%` or `C:\Users`. A faster scanner would be a disk-report change, which the spec puts out of
   scope. Owner: Atlas (spec), then Relay/Shell.
2. **Filtering by a provider with no message metadata gives `backend_error`** (TESTS.md Later 1). Fix in
   `scripts/ps/events.ps1:34`: use `-FilterXPath "*[System[Provider[@Name='…']]]"` (the name is already limited by
   the regex), or fall back to it when the metadata load fails. Owner: Shell.
3. **Policy `version`/targets are coerced loosely** (`"1"`, `true` and `1.0` are accepted). Fix in
   `policy.py:46,68`: use `StrictInt` / `list[StrictStr]`. Owner: Relay.
4. **`levels=[]` returns every level, including verbose** (`events.ps1:32` skips the Level filter when the list is
   empty). The spec doesn't define this case. Either reject it with `min_length=1` on `levels` in `server.py:226`
   or document it.
5. **If `$env:APPDATA` or `$env:ProgramData` is unset** (service-account contexts), `Join-Path` in
   `_common.ps1:76-77` throws outside the per-source `try`. The whole of `list_startup_items` then becomes
   `backend_error` instead of skipping that source. Build the table lazily, or guard it with
   `if ($env:APPDATA)`.
6. **A Pydantic argument error on a write tool** (for example `dry_run="maybe"`) is rejected by the SDK before the
   tool body runs, so it gets no audit line. Nothing runs in that case, so this is about the audit record only.
7. **Cosmetic:** the docstring in `src/windows_admin_mcp/__init__.py` and the description in `.factory/project.json`
   still have the truncated template text (TESTS.md Later 3).

## Gate re-run (this review)

`python -m ruff check .`: "All checks passed!". `python -m pytest -q`: **94 passed, 2 skipped** in 297 s. The 2
skipped are the two opt-in AC 32 live-write tests, which TESTS.md ran with `WINDOWS_ADMIN_MCP_LIVE_WRITES=1`.
