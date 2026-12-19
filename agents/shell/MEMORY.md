# Shell memory

## Pinned

## Lessons
- 2026-12-09: Pester 6 (installed locally even though the build requires ≥5.5) fails a mock with `-ParameterFilter` when nothing matches. Always add a default mock that calls the real command (`Microsoft.PowerShell.Management\Get-ChildItem @PesterBoundParameters`). To fake a non-fatal error, use `Write-Error ...
- 2026-12-09: Script-scope `-WhatIf` doesn't reach module functions, so pass `-WhatIf:$WhatIfPreference` explicitly. In pwsh 7, `ConvertFrom-Json` doesn't unroll arrays, so `@($json | ConvertFrom-Json)` gives a count of 1.
- 2026-12-09: PSScriptAnalyzer also lints tests: helper functions with state-changing verbs (`New-`) need ShouldProcess, so name test helpers `Write-…` or `Get-…`.
