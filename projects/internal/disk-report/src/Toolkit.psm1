# disk-report - reusable functions for internal.
# Keep logic here (testable); keep scripts/ as thin entry points.
Set-StrictMode -Version Latest

function Format-ByteSize {
    <#
    .SYNOPSIS
        Format a byte count as a human-readable, 1024-based size (B, KB, MB, GB, TB).
    .DESCRIPTION
        Values below 1024 are shown as whole bytes ("512 B"); larger values use one decimal
        ("1.5 KB"). Output always uses the invariant culture ('.' as the decimal separator).
    .PARAMETER Bytes
        The number of bytes. Accepts pipeline input.
    .EXAMPLE
        Format-ByteSize -Bytes 1536        # 1.5 KB
    .EXAMPLE
        1048576, 0 | Format-ByteSize       # 1.0 MB, 0 B
    #>
    [CmdletBinding()]
    [OutputType([string])]
    param(
        [Parameter(Mandatory, ValueFromPipeline)]
        [ValidateRange(0, [long]::MaxValue)]
        [long]$Bytes
    )
    process {
        $culture = [cultureinfo]::InvariantCulture
        if ($Bytes -lt 1024) {
            return [string]::Format($culture, '{0} B', $Bytes)
        }
        $units = 'KB', 'MB', 'GB', 'TB'
        $value = [double]$Bytes / 1024
        $index = 0
        while ($value -ge 1024 -and $index -lt $units.Count - 1) {
            $value /= 1024
            $index++
        }
        [string]::Format($culture, '{0:0.0} {1}', $value, $units[$index])
    }
}

function Test-IsLink {
    # True when a file system item is a symlink, junction or other reparse point.
    [OutputType([bool])]
    param([Parameter(Mandatory)][System.IO.FileSystemInfo]$Item)
    [bool]$Item.LinkType -or [bool]($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
}

function Measure-FolderUsage {
    # Sum the size and count the files of one folder. Returns Bytes, Files and Errors.
    [OutputType([pscustomobject])]
    param(
        [Parameter(Mandatory)][string]$LiteralPath,
        [switch]$Recurse
    )
    $readErrors = $null
    $files = @(Get-ChildItem -LiteralPath $LiteralPath -File -Force -Recurse:$Recurse `
            -ErrorAction SilentlyContinue -ErrorVariable readErrors)
    [long]$bytes = 0
    foreach ($file in $files) { $bytes += [long]$file.Length }
    [pscustomobject]@{
        Bytes  = $bytes
        Files  = [int]$files.Count
        Errors = [int]@($readErrors).Count
    }
}

function Get-DiskUsage {
    <#
    .SYNOPSIS
        Report the recursive size and file count of every top-level folder under a path, largest first.
    .DESCRIPTION
        Returns one object per directory directly under -Path with Name, Path, Bytes, Files, Errors and
        Percent (share of the total of all rows). Hidden and system files are counted; symlinks and
        junctions are not followed (a top-level link is reported with 0 bytes). Folders that cannot be
        read are counted in Errors and produce a warning instead of stopping the run.
    .PARAMETER Path
        The folder to analyse. Used literally (wildcards such as [ ] are not expanded).
    .PARAMETER Top
        Return only the N largest rows. Percent is still computed against all rows.
    .PARAMETER IncludeRootFiles
        Add a '<root files>' row for the files directly inside -Path.
    .EXAMPLE
        Get-DiskUsage -Path C:\Users -Top 5
    .EXAMPLE
        Get-DiskUsage -Path /var -IncludeRootFiles | Export-DiskUsageCsv -LiteralPath ./var.csv
    #>
    [CmdletBinding()]
    [OutputType([pscustomobject])]
    param(
        [Parameter(Mandatory)]
        [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
        [string]$Path,

        [ValidateRange(1, 10000)]
        [int]$Top,

        [switch]$IncludeRootFiles
    )
    $root = (Get-Item -LiteralPath $Path -Force).FullName
    $directories = @(Get-ChildItem -LiteralPath $root -Directory -Force)

    $rows = [System.Collections.Generic.List[object]]::new()
    foreach ($dir in $directories) {
        if (Test-IsLink -Item $dir) {
            $usage = [pscustomobject]@{ Bytes = [long]0; Files = 0; Errors = 0 }
        }
        else {
            $usage = Measure-FolderUsage -LiteralPath $dir.FullName -Recurse
        }
        if ($usage.Errors -gt 0) {
            Write-Warning "$($usage.Errors) item(s) could not be read under '$($dir.FullName)'; size may be understated."
        }
        $rows.Add([pscustomobject]@{
                Name = $dir.Name; Path = $dir.FullName
                Bytes = $usage.Bytes; Files = $usage.Files; Errors = $usage.Errors
            })
    }
    if ($IncludeRootFiles) {
        $usage = Measure-FolderUsage -LiteralPath $root
        if ($usage.Errors -gt 0) {
            Write-Warning "$($usage.Errors) item(s) could not be read directly in '$root'."
        }
        $rows.Add([pscustomobject]@{
                Name = '<root files>'; Path = $root
                Bytes = $usage.Bytes; Files = $usage.Files; Errors = $usage.Errors
            })
    }

    [long]$total = 0
    foreach ($row in $rows) { $total += $row.Bytes }

    $rows.Sort([System.Comparison[object]] {
            param($a, $b)
            $byBytes = $b.Bytes.CompareTo($a.Bytes)
            if ($byBytes -ne 0) { return $byBytes }
            [System.StringComparer]::OrdinalIgnoreCase.Compare($a.Name, $b.Name)
        })

    $count = if ($PSBoundParameters.ContainsKey('Top')) { [math]::Min($Top, $rows.Count) } else { $rows.Count }
    for ($i = 0; $i -lt $count; $i++) {
        $row = $rows[$i]
        $percent = if ($total -gt 0) { [math]::Round(100.0 * $row.Bytes / $total, 1) } else { 0.0 }
        [pscustomobject][ordered]@{
            Name    = [string]$row.Name
            Path    = [string]$row.Path
            Bytes   = [long]$row.Bytes
            Files   = [int]$row.Files
            Errors  = [int]$row.Errors
            Percent = [double]$percent
        }
    }
}

function Export-DiskUsageCsv {
    <#
    .SYNOPSIS
        Write disk usage rows to a UTF-8 CSV file (Name, Path, Bytes, Files, Errors, Percent).
    .DESCRIPTION
        Numbers are written raw (no units) using the invariant culture. An existing file is
        overwritten. The parent folder must already exist. Supports -WhatIf and -Confirm.
    .PARAMETER InputObject
        Rows from Get-DiskUsage. Accepts pipeline input.
    .PARAMETER LiteralPath
        Destination CSV file.
    .EXAMPLE
        Get-DiskUsage -Path C:\Data | Export-DiskUsageCsv -LiteralPath C:\Temp\usage.csv
    #>
    [CmdletBinding(SupportsShouldProcess)]
    [OutputType([void])]
    param(
        [Parameter(Mandatory, ValueFromPipeline)]
        [AllowEmptyCollection()]
        [pscustomobject[]]$InputObject,

        [Parameter(Mandatory)]
        [ValidateNotNullOrEmpty()]
        [string]$LiteralPath
    )
    begin {
        $items = [System.Collections.Generic.List[object]]::new()
    }
    process {
        foreach ($item in $InputObject) { $items.Add($item) }
    }
    end {
        $fullPath = $PSCmdlet.GetUnresolvedProviderPathFromPSPath($LiteralPath)
        $parent = Split-Path -Path $fullPath -Parent
        if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
            throw "Cannot write CSV: folder '$parent' does not exist."
        }
        if (-not $PSCmdlet.ShouldProcess($fullPath, "Write $($items.Count) disk usage row(s) to CSV")) {
            return
        }
        $culture = [cultureinfo]::InvariantCulture
        $header = '"Name","Path","Bytes","Files","Errors","Percent"'
        if ($items.Count -eq 0) {
            Set-Content -LiteralPath $fullPath -Value $header -Encoding utf8NoBOM -WhatIf:$false -Confirm:$false
            return
        }
        $items | ForEach-Object {
            [pscustomobject][ordered]@{
                Name    = [string]$_.Name
                Path    = [string]$_.Path
                Bytes   = ([long]$_.Bytes).ToString($culture)
                Files   = ([int]$_.Files).ToString($culture)
                Errors  = ([int]$_.Errors).ToString($culture)
                Percent = ([double]$_.Percent).ToString($culture)
            }
        } | Export-Csv -LiteralPath $fullPath -Encoding utf8NoBOM -WhatIf:$false -Confirm:$false
    }
}

Export-ModuleMember -Function Get-DiskUsage, Format-ByteSize, Export-DiskUsageCsv
