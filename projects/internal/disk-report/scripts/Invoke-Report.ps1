#Requires -Version 7.2
<#
.SYNOPSIS
    Report disk usage of each top-level folder under a path, sorted largest first, with optional CSV export.
.DESCRIPTION
    Measures every directory directly under -Path recursively (bytes and file count) and prints them
    largest first with a readable size and percentage of the total. Hidden/system files are counted,
    symlinks and junctions are not followed, and unreadable items are counted in the Errors column.
.PARAMETER Path
    Folder to analyse (taken literally; brackets in names are fine).
.PARAMETER Top
    Show only the N largest folders (1-10000). Percent stays relative to all folders.
.PARAMETER IncludeRootFiles
    Add a '<root files>' row for files sitting directly in -Path.
.PARAMETER CsvPath
    Also write the raw rows to this CSV file (overwritten if it exists; its folder must exist).
.PARAMETER AsJson
    Emit only a JSON array of the raw rows (for scripts).
.EXAMPLE
    ./scripts/Invoke-Report.ps1 -Path C:\Users -Top 10
.EXAMPLE
    ./scripts/Invoke-Report.ps1 -Path /var -IncludeRootFiles -CsvPath ./var.csv
.EXAMPLE
    ./scripts/Invoke-Report.ps1 -Path . -AsJson
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$Path,

    [ValidateRange(1, 10000)]
    [int]$Top,

    [switch]$IncludeRootFiles,

    [string]$CsvPath,

    [switch]$AsJson
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..' 'src' 'Toolkit.psm1') -Force

# Measure everything once so the Total line covers all folders; Percent is already relative to all rows.
$all = @(Get-DiskUsage -Path $Path -IncludeRootFiles:$IncludeRootFiles)
# Wrap in @() so $rows is always a flat array: an if-statement's output unrolls, giving $null for 0 rows.
$rows = @(if ($PSBoundParameters.ContainsKey('Top')) { $all | Select-Object -First $Top } else { $all })

if ($CsvPath) {
    Export-DiskUsageCsv -InputObject $rows -LiteralPath $CsvPath -WhatIf:$WhatIfPreference
}

if ($AsJson) {
    ConvertTo-Json -InputObject $rows -Depth 3  # $rows is already an array; -AsArray would nest it
    return
}

[long]$total = 0
foreach ($row in $all) { $total += $row.Bytes }
$resolved = (Get-Item -LiteralPath $Path -Force).FullName
$folderCount = @($all | Where-Object Path -NE $resolved).Count  # the <root files> row is not a folder
"Total: $(Format-ByteSize -Bytes $total) in $folderCount folders under $resolved"
$rows | Format-Table -AutoSize -Property Name,
@{ Name = 'Size'; Expression = { Format-ByteSize -Bytes $_.Bytes }; Alignment = 'Right' },
Files, @{ Name = 'Percent'; Expression = { $_.Percent }; FormatString = '0.0' }, Errors

if ($CsvPath -and -not $WhatIfPreference) {
    "CSV written: $((Resolve-Path -LiteralPath $CsvPath).Path)"
}
