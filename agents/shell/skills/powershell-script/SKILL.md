---
name: powershell-script
description: Write a robust PowerShell script with parameters, help and logging.
tags: [powershell, python, cli, scripts]
---

1. `[CmdletBinding(SupportsShouldProcess)]` + `param()` block with types and defaults.
2. Comment-based help (.SYNOPSIS/.EXAMPLE); `$ErrorActionPreference = 'Stop'`.
3. Test with Pester when logic is non-trivial; Python CLIs use argparse and a __main__ guard.
