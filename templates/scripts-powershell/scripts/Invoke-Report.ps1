#Requires -Version 7.2
<#
.SYNOPSIS
    {{description}}
.DESCRIPTION
    Entry script for {{project_title}}: prints a folder report as a table or JSON.
.EXAMPLE
    ./scripts/Invoke-Report.ps1 -Path . -Filter *.ps1 -AsJson
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Path,
    [string]$Filter = '*',
    [int]$Top = 5,
    [switch]$AsJson
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..' 'src' 'Toolkit.psm1') -Force

$report = Get-FolderReport -Path $Path -Filter $Filter -Top $Top
if ($AsJson) {
    $report | ConvertTo-Json -Depth 4
}
else {
    Write-Host "$($report.Files) files, $($report.Bytes) bytes in $($report.Path)"
    $report.Largest | Format-Table -AutoSize
}
