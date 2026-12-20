# Agent guide: factory-ship-root-code

PowerShell 7 automation for customer `internal`.

## Commands (run from this directory, in `pwsh`)

- Install tooling: `./build.ps1 -Task Install`
- Build (parse + PSScriptAnalyzer): `./build.ps1 -Task Build`
- Test (Pester 5): `./build.ps1 -Task Test`
- Everything: `./build.ps1`

Build and Test must pass before you commit; CI runs them on Windows and Linux.

## How to extend

- **New capability**: add an advanced function (`[CmdletBinding()]`, typed and validated params,
  comment-based help, `[OutputType()]`) to `src/Toolkit.psm1` and list it in `Export-ModuleMember`.
  Split into more `.psm1` files under `src/` when the module grows; import them from the entry scripts.
- **New entry script**: `scripts/<Verb>-<Noun>.ps1` with `#Requires -Version 7.2`, a `param()` block,
  `$ErrorActionPreference = 'Stop'`, then import the module and call functions. Keep it thin.
- **Tests**: one `tests/<Module>.Tests.ps1` per module using Pester 5 syntax (`BeforeAll`, `Describe`,
  `It`, `Should -Be`). Use `$TestDrive` for files and `Mock` for external commands (APIs, AD, Exchange...).
- Functions return objects, not formatted text. Format only in entry scripts (`-AsJson` for machines).
- Use approved verbs (`Get-Verb`), `-LiteralPath` for user paths, and `SupportsShouldProcess` for
  anything that changes state so `-WhatIf` works.
- Never hard-code credentials; accept `[pscredential]` params or read `SecretManagement` vaults / env vars.
- Write cross-platform code (`Join-Path`, no aliases) unless a script is explicitly Windows-only - then
  guard it with `if (-not $IsWindows) { throw ... }` and tag its tests.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
