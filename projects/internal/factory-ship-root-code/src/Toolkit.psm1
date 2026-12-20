# factory-ship-root-code - reusable functions for internal.
# Keep logic here (testable); keep scripts/ as thin entry points.
Set-StrictMode -Version Latest

function ConvertTo-Slug {
    <#
    .SYNOPSIS
        Turn arbitrary text into a lowercase, dash-separated slug.
    .EXAMPLE
        'Hello World!' | ConvertTo-Slug   # hello-world
    #>
    [CmdletBinding()]
    [OutputType([string])]
    param(
        [Parameter(Mandatory, ValueFromPipeline)]
        [AllowEmptyString()]
        [string]$Text
    )
    process {
        ($Text.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-')
    }
}

function Get-FolderReport {
    <#
    .SYNOPSIS
        Summarise the files under a folder: count, total bytes and the largest files.
    .EXAMPLE
        Get-FolderReport -Path C:\Data -Filter *.csv -Top 3
    #>
    [CmdletBinding()]
    [OutputType([pscustomobject])]
    param(
        [Parameter(Mandatory)]
        [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
        [string]$Path,

        [string]$Filter = '*',

        [ValidateRange(1, 1000)]
        [int]$Top = 5
    )
    $files = @(Get-ChildItem -LiteralPath $Path -Recurse -File -Filter $Filter -ErrorAction SilentlyContinue)
    $bytes = ($files | Measure-Object -Property Length -Sum).Sum
    [pscustomobject]@{
        Path    = (Resolve-Path -LiteralPath $Path).Path
        Files   = $files.Count
        Bytes   = [long]($bytes ?? 0)
        Largest = @($files | Sort-Object Length -Descending | Select-Object -First $Top |
                ForEach-Object { [pscustomobject]@{ Name = $_.Name; Bytes = $_.Length } })
    }
}

Export-ModuleMember -Function ConvertTo-Slug, Get-FolderReport
