PASS

# TESTS: disk-report (Sentinel, re-check after Patch round 1)

Date: 2026-12-09. Re-ran everything after `FIXES.md`. App code was not changed by me. `tests/Acceptance.Tests.ps1`
(one `Describe` per AC, written from SPEC.md in round 1) is unchanged and still has all four tests that failed before.

## How it was run

| Environment | Command | Result |
|---|---|---|
| Windows 11, pwsh 7.7.0, Pester 6.3.0, PSScriptAnalyzer 1.25.0 | `./build.ps1` | exit 0. Parsed 6 files OK, PSScriptAnalyzer clean. **84 passed, 0 failed, 1 skipped** (the skip is the Linux-only `chmod 000` test) |
| WSL Ubuntu, pwsh 7.x (`~/pwsh7`), Pester 6.3.0, fresh copy of the project in `/tmp/dr` | `./build.ps1` | exit 0. Build clean. **85 passed, 0 failed, 0 skipped** (includes the real `chmod 000` read-error test) |

Separate-process check of the entry script, output parsed with Python's `json` (not `ConvertFrom-Json`):

```
Windows  -Path r (2 subfolders) -AsJson   -> list 2 ['dict', 'dict'] ['a', 'b']
Windows  -Path one (1 subfolder) -AsJson  -> list 1 ['dict'] ['x']
Windows  -Path flat (no subfolders)       -> list 0 []
Windows  -Path 'br[1]' -AsJson            -> list 1 ['dict'] ['s']
Windows  -Path r -Top 1 -AsJson           -> 1 [{'Name': 'a', ..., 'Bytes': 300, 'Percent': 75.0}]
Windows  -Path flat -CsvPath e.csv        -> exit 0, file = header line only
Windows  -Path r -IncludeRootFiles -CsvPath r.csv -> Total line, table, "CSV written", csv.reader: header + 3 rows, raw numbers
Windows  -Path ./does-not-exist           -> exit 1
Windows  -CsvPath <missing parent>\x.csv  -> exit 1
Linux    -Path /tmp/drp -AsJson           -> list 3 ['a', 'b', 'flat']
Linux    -Path /tmp/drp/flat -AsJson      -> []
```

## Round 1 bugs

1. `-AsJson` nested array `[[...]]`: **fixed**. JSON is a flat array for 0, 1 and several rows on both OSes.
2. No subfolders crashed `-CsvPath` and printed `[null]` with `-AsJson`: **fixed**. Header-only CSV with exit 0, and `[]`.

## Acceptance criteria

| AC | Result | Notes |
|---|---|---|
| 1 six rows in order | PASS | |
| 2 big row (500 B, 2 files, 0 errors, full path) | PASS | |
| 3 `.hidden` counted (Hidden+System on Windows) | PASS | |
| 4 empty row all zero | PASS | |
| 5 tie-break | PASS | case-insensitive too |
| 6 percent 74.6 / 7.5 | PASS | |
| 7 `-Top` | PASS | range 1-10000 enforced |
| 8 `-IncludeRootFiles` | PASS | 7 rows, `<root files>` 7 B / 1 file, big 73.9 |
| 9 property order and types | PASS | |
| 10 brackets in path | PASS | module test plus entry script with `br[1]` |
| 11 missing / file path throws | PASS | |
| 12 no subfolders gives zero rows | PASS | module **and** entry script (`[]`, header-only CSV) |
| 13 `Format-ByteSize` | PASS | |
| 14 CSV header, rows, no BOM | PASS | |
| 15 CSV `-WhatIf` / missing parent | PASS | |
| 16 read errors counted, not fatal | PASS | mocked on both OSes, plus a real `chmod 000` folder on Linux |
| 17 entry script `-AsJson` / `-CsvPath` | PASS | 6 objects with `big` first; CSV has 6 data rows |
| 18 invalid path exits non-zero | PASS | exit 1 |
| 19 `Total:` line + `Size` column | PASS | automated, and checked by hand above |
| 20 `./build.ps1` exits 0, CI Windows + Linux | PASS (local) | `./build.ps1` exits 0 on Windows and on Linux. **No GitHub Actions run exists yet**: the branch is not pushed and the project files are untracked. Check `.github/workflows/internal-disk-report.yml` turns green on the PR before merging |
| 21 README documents usage, params, CSV columns, rules | PASS | unchanged since round 1 |
| Links not followed (spec rule) | PASS | junction (Windows) / symlink (Linux) at top level gives 0 B |
