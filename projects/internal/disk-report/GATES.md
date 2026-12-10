PASS

# Gates

## install: `pwsh -NoProfile -File build.ps1 -Task Install` -> exit 0 (0.7s)
```
PSScriptAnalyzer 1.25.0 already installed
Pester 6.3.0 already installed
```

## build: `pwsh -NoProfile -File build.ps1 -Task Build` -> exit 0 (3.8s)
```
Parsed 6 files OK

PSScriptAnalyzer: clean
```

## test: `pwsh -NoProfile -File build.ps1 -Task Test` -> exit 0 (7.4s)
```
576 as 1.0 MB[0m[90m 2ms[0m
[32m  [+] formats 1073741824 as 1.0 GB[0m[90m 2ms[0m
[32m  [+] formats 1099511627776 as 1.0 TB[0m[90m 2ms[0m
[32m  [+] formats 2251799813685248 as 2048.0 TB[0m[90m 2ms[0m
[32m  [+] accepts pipeline input[0m[90m 2ms[0m
[32m  [+] uses the invariant culture[0m[90m 3ms[0m
[32m  [+] rejects negative values[0m[90m 3ms[0m
[0m
[92mDescribing Get-DiskUsage[0m
[32m  [+] returns every top-level folder, largest first[0m[90m 5ms[0m
[32m  [+] measures folders recursively with full paths[0m[90m 7ms[0m
[32m  [+] counts hidden folders and files[0m[90m 3ms[0m
[32m  [+] reports an empty folder as zero[0m[90m 7ms[0m
[32m  [+] breaks size ties by name[0m[90m 2ms[0m
[32m  [+] computes percent of the total[0m[90m 3ms[0m
[32m  [+] limits rows with -Top but keeps percent relative to all rows[0m[90m 24ms[0m
[32m  [+] adds a root files row with -IncludeRootFiles[0m[90m 31ms[0m
[32m  [+] returns typed properties in a fixed order[0m[90m 5ms[0m
[32m  [+] treats paths with brackets literally[0m[90m 16ms[0m
[32m  [+] throws for a missing path[0m[90m 4ms[0m
[32m  [+] throws for a file path[0m[90m 3ms[0m
[32m  [+] returns nothing for a folder without subfolders[0m[90m 13ms[0m
[32m  [+] does not follow a top-level link[0m[90m 17ms[0m
[31;1mWrite-Error: [31;1mAccess to the path is denied.[0m
[31;1m[31;1m[0m
[32m  [+] counts read errors per row, warns and continues[0m[90m 136ms[0m
[0m
[92mDescribing Export-DiskUsageCsv[0m
[32m  [+] writes the expected header and rows[0m[90m 25ms[0m
[32m  [+] writes UTF-8 without BOM and overwrites an existing file[0m[90m 11ms[0m
[32m  [+] writes invariant numbers under another culture[0m[90m 7ms[0m
[32m  [+] writes only the header for no rows[0m[90m 6ms[0m
What if: Performing the operation "Write 6 disk usage row(s) to CSV" on target "C:\Users\choat\AppData\Local\Temp\Pester_vf0p\whatif.csv".
[32m  [+] creates no file with -WhatIf[0m[90m 5ms[0m
[32m  [+] throws when the parent folder does not exist[0m[90m 4ms[0m
[0m
[92mDescribing Invoke-Report.ps1[0m
[32m  [+] emits only JSON with -AsJson[0m[90m 42ms[0m
[32m  [+] emits a JSON array even for a single row[0m[90m 37ms[0m
[32m  [+] emits an empty JSON array for a folder without subfolders[0m[90m 22ms[0m
[32m  [+] writes a header-only CSV for a folder without subfolders[0m[90m 29ms[0m
[32m  [+] writes a CSV with -CsvPath[0m[90m 49ms[0m
What if: Performing the operation "Write 6 disk usage row(s) to CSV" on target "C:\Users\choat\AppData\Local\Temp\Pester_vf0p\script-whatif.csv".
[32m  [+] passes -WhatIf through to the CSV export[0m[90m 47ms[0m
[32m  [+] prints a Total line and a Size column by default[0m[90m 41ms[0m
[32m  [+] exits non-zero for an invalid path[0m[90m 609ms[0m
[97mTests completed in 5.26s[0m
[32mTests Passed: 84, [0m[90mFailed: 0, [0m[93mSkipped: 1, [0m[90mInconclusive: 0, [0m[90mNotRun: 0[0m
```

