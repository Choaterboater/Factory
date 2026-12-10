# disk-report

Find out what is eating a disk. Point `disk-report` at a folder: it measures every top-level
subfolder recursively (bytes and file count), lists them largest first with a readable size and a
percentage of the total, and can also write the rows to a CSV file.

Customer: **internal** · Template: `scripts-powershell` · Requires PowerShell 7.2+ (`pwsh`) on Windows or Linux.

## Install, build, test

Run these from this folder in `pwsh`:

```powershell
./build.ps1 -Task Install   # Pester 5.5+ and PSScriptAnalyzer 1.21+ (CurrentUser scope)
./build.ps1 -Task Build     # parse every script + PSScriptAnalyzer
./build.ps1 -Task Test      # Pester tests (tests/*.Tests.ps1), results in testResults.xml (git-ignored)
./build.ps1                 # Build + Test
```

## Run

```powershell
pwsh -NoProfile -File scripts/Invoke-Report.ps1 -Path .
./scripts/Invoke-Report.ps1 -Path C:\Users -Top 10
./scripts/Invoke-Report.ps1 -Path /var -IncludeRootFiles -CsvPath ./var-usage.csv
./scripts/Invoke-Report.ps1 -Path D:\Data -CsvPath D:\Temp\usage.csv -WhatIf
./scripts/Invoke-Report.ps1 -Path . -AsJson | ConvertFrom-Json
```

Example output:

```
Total: 49.9 KB in 4 folders under D:\work\disk-report

Name            Size Files Percent Errors
----            ---- ----- ------- ------
<root files> 27.3 KB     7    54.8      0
tests        11.0 KB     1    22.0      0
src           8.0 KB     1    16.0      0
```

### Parameters (`scripts/Invoke-Report.ps1`)

| Parameter | Description |
|---|---|
| `-Path <folder>` | **Required.** Folder to analyse. Taken literally, so names with `[` `]` work. A missing path or a file exits with a non-zero code. |
| `-Top <n>` | Show only the `n` largest rows (1–10000). `Percent` stays relative to the total of all rows, and the `Total:` line covers everything. |
| `-IncludeRootFiles` | Add a `<root files>` row for files directly inside `-Path` (non-recursive). |
| `-CsvPath <file>` | Also write the shown rows to this CSV file. Overwrites an existing file; its folder must exist. Prints `CSV written: <path>`. |
| `-AsJson` | Print only a JSON array of the raw rows (no header, no table) for other scripts. |
| `-WhatIf` / `-Confirm` | Preview / confirm the CSV write. Nothing is written with `-WhatIf`. |

### CSV columns

UTF-8 without BOM, every field quoted, raw numbers with `.` as decimal separator:

```
"Name","Path","Bytes","Files","Errors","Percent"
```

| Column | Meaning |
|---|---|
| `Name` | Folder name (or `<root files>`) |
| `Path` | Full path |
| `Bytes` | Total logical size of all files below it, recursive |
| `Files` | Number of files below it, recursive (directories are not counted) |
| `Errors` | Number of items that could not be read |
| `Percent` | `round(100 * Bytes / total of all rows, 1)`; `0` when the total is 0 |

## Rules

- **Rows**: one per directory directly under `-Path`; files directly in `-Path` only with `-IncludeRootFiles`.
- **Sort**: `Bytes` descending, then `Name` ascending (ordinal, case-insensitive).
- **Hidden / system files** are counted (`Get-ChildItem -Force`), on Windows too.
- **Links**: symlinks, junctions and other reparse points are not followed. A top-level folder that is
  itself a link is listed with `0` bytes and `0` files.
- **Size** is the logical file size (`Length`), not size on disk.
- **Errors**: unreadable items (e.g. access denied) are counted in `Errors`, one warning is shown per
  affected row, and the run continues. Such a row's size may be understated.
- **Sizes** are 1024-based (`B, KB, MB, GB, TB`): below 1 KB whole bytes (`1023 B`), otherwise one
  decimal (`1.5 KB`, `1.0 MB`).

## Use the module directly

```powershell
Import-Module ./src/Toolkit.psm1
Get-DiskUsage -Path $HOME -Top 5 | Format-Table
Get-DiskUsage -Path C:\Data -IncludeRootFiles | Export-DiskUsageCsv -LiteralPath C:\Temp\data.csv
Format-ByteSize -Bytes 1536     # 1.5 KB
```

| Function | Returns |
|---|---|
| `Get-DiskUsage -Path <string> [-Top <int>] [-IncludeRootFiles]` | Objects with `Name, Path, Bytes [long], Files [int], Errors [int], Percent [double]` |
| `Format-ByteSize -Bytes <long>` (pipeline) | Readable size string |
| `Export-DiskUsageCsv -InputObject <rows> (pipeline) -LiteralPath <file> [-WhatIf]` | Nothing; writes the CSV |

## Layout

```
src/Toolkit.psm1                # Get-DiskUsage, Format-ByteSize, Export-DiskUsageCsv
scripts/Invoke-Report.ps1       # entry script: params, output formatting
tests/Toolkit.Tests.ps1         # Pester unit tests (fixture built in $TestDrive)
tests/Acceptance.Tests.ps1      # one Describe per acceptance criterion in SPEC.md
build.ps1                       # Install | Build | Test | All
PSScriptAnalyzerSettings.psd1   # lint rules
SPEC.md, TESTS.md, REVIEW.md    # spec, QA report, code review
```

## Test and review status

Last verified 2026-12-09 with `./build.ps1` (exit 0):

- **Windows 11**, pwsh 7.7, Pester 6.3, PSScriptAnalyzer 1.25: build clean, **84 passed, 0 failed, 1 skipped**
  (the skip is a Linux-only `chmod 000` read-error test).
- **Linux** (WSL Ubuntu, pwsh 7): **85 passed, 0 failed, 0 skipped**.
- All 21 acceptance criteria in SPEC.md pass (see [TESTS.md](TESTS.md)). The entry script was also run as a separate
  process and its `-AsJson` output parsed with Python's `json` for 0, 1 and several rows.
- CI (`.github/workflows/internal-disk-report.yml`, Windows + Linux) runs on the pull request.

Known limitations from [REVIEW.md](REVIEW.md) (none block release):

- `-AsJson -WhatIf -CsvPath` together print the `What if: ...` line on stdout before the JSON, so that output is not
  pure JSON. Don't combine `-WhatIf` with `-AsJson` when another program reads the output.
- Each top-level folder's file list is collected in memory before summing, so a folder with millions of files uses a
  lot of memory.
