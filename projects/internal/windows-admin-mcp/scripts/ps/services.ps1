# List every Windows service from one Win32_Service query. Params: {} (filtering and paging are in Python).
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $null = Read-Params
    $startMap = @{ auto = 'automatic'; manual = 'manual'; disabled = 'disabled' }
    $items = [System.Collections.Generic.List[object]]::new()
    foreach ($s in @(Get-CimInstance -ClassName Win32_Service)) {
        $mode = ([string]$s.StartMode).ToLowerInvariant()
        $items.Add([ordered]@{
                name         = [string]$s.Name
                display_name = [string]$s.DisplayName
                state        = ([string]$s.State).ToLowerInvariant()
                start_type   = if ($startMap.ContainsKey($mode)) { $startMap[$mode] } else { $mode }
                account      = [string]$s.StartName
                binary_path  = [string]$s.PathName
                description  = [string]$s.Description
            })
    }
    Write-Result ([ordered]@{ status = 'ok'; items = $items })
}
