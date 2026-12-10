# FIXES: disk-report (Patch)

Date: 2026-12-09. Round 1 fixes for the TESTS.md and REVIEW.md findings. `src/Toolkit.psm1` is unchanged.
No test was weakened or removed.

## TESTS bug 1 / REVIEW problem 1: `-AsJson` emitted a nested array `[[...]]`

- Cause: `ConvertTo-Json -InputObject $rows -AsArray` wraps its input in another array, even when the input is
  already an array. You can see it with `ConvertTo-Json -InputObject @(1,2) -AsArray`, which gives `[[1,2]]`.
- Fix (`scripts/Invoke-Report.ps1`): removed `-AsArray`. `$rows` is now always a flat array (see the next fix),
  so `-InputObject $rows` gives `[]`, `[{...}]` or `[{...},...]`.
- Checked in a separate `pwsh -File` process, with the output parsed by Python's `json`: 2 rows → `list 2 [dict, dict]`,
  `-Top 1` → `list 1 [dict]`, no subfolders → `list 0`.

## TESTS bug 2 / REVIEW problem 2: no subfolders crashed `-CsvPath` and printed `[null]` with `-AsJson`

- Cause: `$rows = if (...) {...} else { $all }`. The `if` statement's output unrolls, so 0 rows gives `$null`
  and 1 row gives a scalar.
- Fix: `$rows = @(if (...) { $all | Select-Object -First $Top } else { $all })`. An empty array binds to
  `Export-DiskUsageCsv`'s `[AllowEmptyCollection()]` parameter, so the script writes a header-only CSV and exits 0.
  `-AsJson` prints `[]`.

## REVIEW problem 3: the project's own tests hid bug 1

`tests/Toolkit.Tests.ps1`, `Describe 'Invoke-Report.ps1'`:
- `emits only JSON with -AsJson` now parses with `ConvertFrom-Json -NoEnumerate`, so the pipeline can't unroll the
  outer array. It also checks that the first element has a `Name` property.
- `emits a JSON array even for a single row` now parses the JSON and checks for exactly 1 element named `big`.
- New: `emits an empty JSON array for a folder without subfolders` checks that the output is `[]`.
- New: `writes a header-only CSV for a folder without subfolders` checks that the script doesn't throw, the file
  exists and it has 1 line.
- I ran these tests against the old script first: the `-AsJson` test and both no-subfolder tests failed. They pass
  after the fix.

## REVIEW problem 4: AC20 (`./build.ps1` must pass)

`./build.ps1` on Windows (pwsh 7.7, Pester 6.3): Build clean (PSScriptAnalyzer), **Test: 84 passed, 0 failed,
1 skipped** (the Linux-only chmod test). This includes all of `tests/Acceptance.Tests.ps1`. The gate runner
writes GATES.md, so I left it alone; it will be regenerated on the next gate run.
