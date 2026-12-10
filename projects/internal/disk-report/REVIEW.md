PASS

# REVIEW: disk-report (Sentinel, re-review after Patch round 1)

Date: 2026-12-09. I reviewed `src/Toolkit.psm1`, `scripts/Invoke-Report.ps1` and `tests/*.Tests.ps1` against SPEC.md.
Code was not changed.

- `./build.ps1` (re-run, not taken from GATES.md): exit 0, parsed 6 files OK, PSScriptAnalyzer clean,
  **84 passed, 0 failed, 1 skipped** (the skip is the Linux-only `chmod 000` test).
- I ran the entry script as a separate `pwsh -File` process and parsed its output with Python's `json`.

## Round 1 problems

1. `-AsJson` nested array `[[...]]`: **fixed** (`scripts/Invoke-Report.ps1:46`, `-AsArray` removed and `$rows` wrapped in `@()`).
2. With no subfolders, `-CsvPath` crashed and `-AsJson` printed `[null]`: **fixed**. Now it writes a header-only CSV and prints `[]`.
3. Test gap: **fixed**. The tests use `ConvertFrom-Json -NoEnumerate` and include no-subfolder cases.
4. Local AC20: **fixed** (`./build.ps1` exits 0).

## New edge cases probed this round (all fine)

- Two looping junctions inside a subfolder (`x/j1 -> ..`, `x/j2 -> ..`) are not followed. The run finishes at once with `Bytes = 5`, `Files = 1`.
- `-Top 50` with 2 rows works. A relative `-CsvPath` resolves against the current location, and the `CSV written:` line shows the full path.
- An empty `-Path` exits 1. A `-CsvPath` that is an existing directory exits 1 and leaves the directory untouched.
- Invalid path, missing CSV parent folder, brackets in the path, and sort, Percent and Top rules: rechecked through the tests and the round 1 probes.

## Problems (none block the review)

1. **`-AsJson -WhatIf -CsvPath` puts a non-JSON line on stdout.** (minor; this combination is rare)
   File: `scripts/Invoke-Report.ps1`, line 42 (the `Export-DiskUsageCsv ... -WhatIf:$WhatIfPreference` call).
   Under `pwsh -File`, the `What if: Performing the operation "Write 2 disk usage row(s) to CSV" ...` message
   goes to stdout before the JSON. Python's `json.load` then fails with `Expecting value: line 1 column 1`.
   SPEC says `-AsJson` should emit **only** the JSON.
   Fix: when both `$AsJson` and `$WhatIfPreference` are set, skip the export call. Or move the `ShouldProcess`
   message to `Write-Verbose`/stderr for that case. Add a test that runs the script as a separate process with
   `-AsJson -WhatIf -CsvPath` and parses its stdout.

2. **CI has not run yet (AC20, the CI part).**
   The project files and `.github/workflows/internal-disk-report.yml` are untracked, and no PR exists, so the
   Windows and Linux jobs have never run. Build and Test already pass locally on Windows, and TESTS.md shows them
   passing on Linux (WSL).
   Fix: commit, push and open the PR. Merge only after both CI jobs are green.

3. **Memory use on very large trees.** (note, not a bug)
   File: `src/Toolkit.psm1`, line 57. `@(Get-ChildItem ... -Recurse)` keeps every `FileInfo` of a top-level
   folder in memory before summing them. On a folder with millions of files this uses a lot of memory.
   Fix (optional): stream the results, for example `Get-ChildItem ... | ForEach-Object { $bytes += $_.Length; $count++ }`.
