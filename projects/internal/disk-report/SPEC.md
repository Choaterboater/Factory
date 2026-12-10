# SPEC: disk-report

Customer: `internal` · Template: `scripts-powershell` · Owner of plan: Atlas · Builder: **Shell** · Reviewer: **Sentinel**

## What it is and who it is for

`disk-report` is a PowerShell 7 command-line tool for internal admins and developers who need to find out
what is eating a disk. Point it at a folder; it measures every top-level subfolder recursively (bytes and
file count), lists them largest first with a human-readable size and a percentage of the total, and can
also write the same rows to a CSV file for spreadsheets or tickets. Logic lives in a tested module;
the entry script only formats output. It runs the same on Windows and Linux.

No RESEARCH.md or REVERSE.md exists for this job; the plan is based on the job description and the
scaffold's `AGENTS.md` (module + thin entry script + Pester 5, `-AsJson` for machines,
`SupportsShouldProcess` for state changes, `-LiteralPath` for user paths).

## Language, framework, how it runs

- PowerShell **7.2+** (`pwsh`), Pester 5.5+, PSScriptAnalyzer 1.21+ (installed by `./build.ps1 -Task Install`).
- Module: `src/Toolkit.psm1`. Entry script: `scripts/Invoke-Report.ps1` (kept as the name because
  `.factory/project.json` `run` already points at it).
- Run: `pwsh -NoProfile -File scripts/Invoke-Report.ps1 -Path <folder> [-Top <n>] [-IncludeRootFiles] [-CsvPath <file>] [-AsJson] [-WhatIf]`
- Build: `./build.ps1 -Task Build` · Test: `./build.ps1 -Task Test` · CI: `.github/workflows/internal-disk-report.yml` (Windows + Linux).

## Features

1. **Measure top-level folders** – `Get-DiskUsage` returns one object per directory directly under `-Path`,
   with recursive size and file count.
2. **Sorted, ranked output** – largest first, deterministic tie-break, optional `-Top N`, percent of total.
3. **Root files row (opt-in)** – `-IncludeRootFiles` adds one row for files sitting directly in `-Path`.
4. **CSV export** – `Export-DiskUsageCsv` / `-CsvPath` writes raw rows to CSV; honours `-WhatIf`.
5. **Human and machine output** – table with readable sizes (`Format-ByteSize`) by default, `-AsJson` for scripts.
6. **Robust scanning** – hidden/system files counted, links not followed, unreadable folders do not abort the run.

## Rules pinned down (do not reinterpret)

| Topic | Rule |
|---|---|
| Top-level item | A directory whose parent is exactly `-Path`. Files directly in `-Path` are **not** rows unless `-IncludeRootFiles`. |
| Size | Sum of `Length` of every file under the folder, recursive, including hidden/system files (`Get-ChildItem -Force`). Logical size, not size-on-disk. |
| Files | Count of files (not directories) under the folder, recursive. |
| Links | Symlinks / junctions / reparse points are **not followed** (no `-FollowSymlink`). A top-level directory that is itself a link is reported with `Bytes = 0`, `Files = 0`. |
| Errors | Access-denied (or any per-item read error) is counted in that row's `Errors` property and one `Write-Warning` is emitted per affected row; the run continues. |
| Sort | `Bytes` descending, then `Name` ascending (case-insensitive, ordinal). |
| `-Top` | `[ValidateRange(1, 10000)]`; applied **after** sorting; `Percent` is still computed against the total of **all** rows. |
| Percent | `[math]::Round(100 * Bytes / Total, 1)` where Total = sum of `Bytes` of all rows (incl. root-files row if present). If Total is 0, every `Percent` is `0`. |
| Root-files row | `Name = '<root files>'`, `Path` = resolved `-Path`, `Bytes`/`Files` = files directly in `-Path` (non-recursive). Sorted like any other row. |
| Path input | `-Path` is `[Parameter(Mandatory)]`, validated with `Test-Path -LiteralPath $_ -PathType Container`, used with `-LiteralPath` everywhere (brackets like `a[1]` must work). |
| Byte format | `Format-ByteSize`: 1024-based, units `B, KB, MB, GB, TB`, invariant culture. `< 1024` → `"<n> B"` with no decimals; otherwise one decimal: `1536` → `"1.5 KB"`, `1048576` → `"1.0 MB"`, `0` → `"0 B"`. |
| CSV | `Export-Csv -NoTypeInformation -Encoding utf8NoBOM`, columns exactly `Name,Path,Bytes,Files,Errors,Percent` in that order, raw numbers (no units), invariant culture (`.` decimal). Overwrites an existing file. Parent directory must exist, otherwise throw. |
| Output object | `[pscustomobject]` with properties in order `Name` [string], `Path` [string, full path], `Bytes` [long], `Files` [int], `Errors` [int], `Percent` [double]. |

## Module API (`src/Toolkit.psm1`)

All advanced functions with `[CmdletBinding()]`, `[OutputType()]`, comment-based help (SYNOPSIS + EXAMPLE).

- `Get-DiskUsage -Path <string> [-Top <int>] [-IncludeRootFiles]` → `[pscustomobject[]]` per rules above.
- `Format-ByteSize -Bytes <long>` (pipeline-able, `[ValidateRange(0, [long]::MaxValue)]`) → `[string]`.
- `Export-DiskUsageCsv -InputObject <pscustomobject[]> (pipeline) -LiteralPath <string>` with
  `SupportsShouldProcess`; returns nothing. Collect pipeline input, write once in `end {}`.
- Remove the template's `ConvertTo-Slug` and `Get-FolderReport` (and their tests); `Export-ModuleMember`
  lists exactly `Get-DiskUsage, Format-ByteSize, Export-DiskUsageCsv`.

## Entry script (`scripts/Invoke-Report.ps1`)

`#Requires -Version 7.2`, `[CmdletBinding(SupportsShouldProcess)]`, params `-Path` (mandatory),
`-Top`, `-IncludeRootFiles`, `-CsvPath`, `-AsJson`. `$ErrorActionPreference = 'Stop'`, import module, then:

- Default: write a table with columns `Name, Size (Format-ByteSize), Files, Percent, Errors`, preceded by
  one line `Total: <formatted> in <n> folders under <resolved path>`.
- `-AsJson`: emit **only** `ConvertTo-Json -Depth 3 -AsArray` of the raw rows to stdout (no header line, no table).
- `-CsvPath`: also call `Export-DiskUsageCsv` (passing `-WhatIf` through); print `CSV written: <path>` unless `-AsJson` or `-WhatIf`.
- Invalid `-Path` → error and process exit code ≠ 0.

## Test fixture (build in `$TestDrive` in `BeforeAll`, bytes via `[IO.File]::WriteAllBytes`)

```
root/
  big/a.bin            300 bytes
  big/nested/b.bin     200 bytes      -> big   = 500 B, 2 files
  .hidden/d.bin        100 bytes      -> .hidden = 100 B, 1 file (on Windows also set the Hidden attribute on .hidden and d.bin)
  small/c.bin           50 bytes      -> small = 50 B, 1 file
  tie-b/x.bin           10 bytes
  tie-a/y.bin           10 bytes
  empty/                (no files)    -> empty = 0 B, 0 files
  root.txt               7 bytes      (only counted with -IncludeRootFiles)
```

Total without root files = 670. Expected order: `big, .hidden, small, tie-a, tie-b, empty`.

## Acceptance criteria

Each is checkable by Sentinel; AC 1–17 must be covered by Pester tests in `tests/Toolkit.Tests.ps1`.

1. `Get-DiskUsage -Path root` returns exactly 6 rows, names `big, .hidden, small, tie-a, tie-b, empty` in that order.
2. Row `big` has `Bytes = 500`, `Files = 2`, `Errors = 0`; `Path` equals the full path of `root/big`.
3. Row `.hidden` has `Bytes = 100` (hidden files and folders are counted, on Windows too).
4. Row `empty` has `Bytes = 0`, `Files = 0`, `Percent = 0`.
5. `tie-a` comes before `tie-b` (name tie-break).
6. `big.Percent` is `74.6` (500/670) and `small.Percent` is `7.5`.
7. `-Top 2` returns exactly `big, .hidden`, and `big.Percent` is still `74.6`.
8. `-IncludeRootFiles` returns 7 rows; the row `<root files>` has `Bytes = 7`, `Files = 1`, and `big.Percent` is `73.9` (500/677).
9. Row properties are in order `Name, Path, Bytes, Files, Errors, Percent`; `Bytes` is `[long]`.
10. A path containing brackets (e.g. `$TestDrive/data[1]` with one subfolder) works and returns its row.
11. A missing path throws (`Should -Throw`); a file path (not folder) throws.
12. A folder with no subdirectories returns an empty result (zero rows), not an error.
13. `Format-ByteSize`: `0 → "0 B"`, `1023 → "1023 B"`, `1024 → "1.0 KB"`, `1536 → "1.5 KB"`, `1048576 → "1.0 MB"`, `1073741824 → "1.0 GB"`, and pipeline input works.
14. `Export-DiskUsageCsv` writes a file whose first line is exactly `"Name","Path","Bytes","Files","Errors","Percent"` and `Import-Csv` yields 6 rows with `big` first and `Bytes = '500'`.
15. `Export-DiskUsageCsv -WhatIf` creates no file; exporting to a path whose parent folder doesn't exist throws.
16. A read error is counted, not fatal: with `Mock Get-ChildItem` (module scope) producing a non-terminating error for one folder, that row has `Errors ≥ 1`, a warning is emitted, and the other rows are still returned.
17. Entry script: `& scripts/Invoke-Report.ps1 -Path root -AsJson | ConvertFrom-Json` gives 6 objects with `big` first; with `-CsvPath $TestDrive/out.csv` the CSV exists with 6 data rows.
18. `pwsh -NoProfile -File scripts/Invoke-Report.ps1 -Path ./does-not-exist` exits with a non-zero code.
19. `pwsh -NoProfile -File scripts/Invoke-Report.ps1 -Path .` prints a `Total:` line and a table with a `Size` column (manual check).
20. `./build.ps1` (Build + Test) exits 0 locally with PSScriptAnalyzer clean, and the CI workflow passes on Windows and Linux.
21. README.md documents usage, every parameter, the CSV columns, and the link/hidden/error rules.

## Task list

1. **Shell** – Implement `Format-ByteSize` in `src/Toolkit.psm1` + tests. Done when AC 13 passes.
2. **Shell** – Implement `Get-DiskUsage` (sort, `-Top`, percent, root-files row, links, error counting) + fixture tests; remove template `ConvertTo-Slug`/`Get-FolderReport` and their tests; update `Export-ModuleMember`. Done when AC 1–12 and 16 pass.
3. **Shell** – Implement `Export-DiskUsageCsv` with `SupportsShouldProcess` + tests. Done when AC 14–15 pass.
4. **Shell** – Rewrite `scripts/Invoke-Report.ps1` per the entry-script section + tests. Done when AC 17–19 pass.
5. **Herald** – Update `README.md` (usage, parameters, CSV columns, rules table). Done when AC 21 is met.
6. **Sentinel** – Run `./build.ps1`, review against AC 1–21, confirm CI green on both OSes. Done when AC 20 passes and every AC is ticked.
