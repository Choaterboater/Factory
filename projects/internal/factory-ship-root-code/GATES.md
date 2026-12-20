PASS

# Gates

## install: `pwsh -NoProfile -File build.ps1 -Task Install` -> exit 0 (0.7s)
```
PSScriptAnalyzer 1.25.0 already installed
Pester 6.3.0 already installed
```

## build: `pwsh -NoProfile -File build.ps1 -Task Build` -> exit 0 (2.2s)
```
Parsed 5 files OK

PSScriptAnalyzer: clean
```

## test: `pwsh -NoProfile -File build.ps1 -Task Test` -> exit 0 (2.8s)
```
[95mPester v6.3.0[0m
[95m
[95mRunning tests from 1 files.[0m
[95m
[95mRunning tests from 'D:\factory\worktrees\internal-factory-ship-root-code\projects\internal\factory-ship-root-code\tests\Toolkit.Tests.ps1'[0m
[92mDescribing ConvertTo-Slug[0m
[32m  [+] converts Hello World! to hello-world[0m[90m 98ms[0m
[32m  [+] converts   Multiple   spaces   to multiple-spaces[0m[90m 3ms[0m
[32m  [+] converts already-a-slug to already-a-slug[0m[90m 31ms[0m
[32m  [+] converts  to [0m[90m 4ms[0m
[32m  [+] accepts pipeline input[0m[90m 5ms[0m
[0m
[92mDescribing Get-FolderReport[0m
[32m  [+] counts files recursively[0m[90m 30ms[0m
[32m  [+] applies the filter and orders the largest files first[0m[90m 13ms[0m
[32m  [+] rejects a missing folder[0m[90m 28ms[0m
[0m
[92mDescribing Invoke-Report.ps1[0m
[32m  [+] emits JSON[0m[90m 42ms[0m
[97mTests completed in 810ms[0m
[32mTests Passed: 9, [0m[90mFailed: 0, [0m[90mSkipped: 0, [0m[90mInconclusive: 0, [0m[90mNotRun: 0[0m
```

