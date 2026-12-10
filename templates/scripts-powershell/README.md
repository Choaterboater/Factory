# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `scripts-powershell` (PowerShell 7 module + scripts)

## Quick start

```powershell
./build.ps1 -Task Install     # Pester 5 + PSScriptAnalyzer (CurrentUser scope)
./build.ps1                   # parse + analyze + test
./scripts/Invoke-Report.ps1 -Path C:\Data -Filter *.csv
./scripts/Invoke-Report.ps1 -Path . -AsJson
```

Use the functions interactively:

```powershell
Import-Module ./src/Toolkit.psm1
'Quarterly Report 2026' | ConvertTo-Slug
Get-FolderReport -Path $HOME\Downloads -Top 10
```

## Layout

```
src/Toolkit.psm1                # functions (the testable logic)
scripts/Invoke-Report.ps1       # entry scripts: parse params, call module, format output
tests/*.Tests.ps1               # Pester 5
build.ps1                       # Install | Build | Test | All
PSScriptAnalyzerSettings.psd1   # lint rules
```

Requires PowerShell 7.2+ (`pwsh`). Windows PowerShell 5.1 is not supported.
