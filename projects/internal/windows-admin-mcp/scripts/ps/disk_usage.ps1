# Disk usage of the folders under a path, via disk-report's module (not its script, whose warnings
# would land on stdout). Params: {path, top, include_root_files, module}.
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $p = Read-Params
    Import-Module -Name ([string]$p['module']) -Force -WarningAction SilentlyContinue
    $rows = @(Get-DiskUsage -Path ([string]$p['path']) -IncludeRootFiles:([bool]$p['include_root_files']) `
            -WarningAction SilentlyContinue)
    [long]$total = 0
    foreach ($row in $rows) { $total += [long]$row.Bytes }

    $top = [math]::Min([int]$p['top'], $rows.Count)
    $items = [System.Collections.Generic.List[object]]::new()
    for ($i = 0; $i -lt $top; $i++) {
        $row = $rows[$i]
        $items.Add([ordered]@{
                name    = [string]$row.Name
                path    = [string]$row.Path
                bytes   = [long]$row.Bytes
                size    = Format-ByteSize -Bytes ([long]$row.Bytes)
                files   = [int]$row.Files
                errors  = [int]$row.Errors
                percent = [double]$row.Percent
            })
    }
    Write-Result ([ordered]@{ status = 'ok'; items = $items; total_bytes = $total; row_count = $rows.Count })
}
