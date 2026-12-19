# List startup items from the Run/RunOnce keys and the two Startup folders. Params: {}.
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $null = Read-Params
    $items = [System.Collections.Generic.List[object]]::new()
    $skipped = [System.Collections.Generic.List[string]]::new()
    $sources = ConvertTo-StartupSourceTable

    foreach ($source in $sources.Keys) {
        $def = $sources[$source]
        $canToggle = [bool]$def.Approved
        try {
            if ($def.Kind -eq 'reg') {
                $key = Get-Item -LiteralPath $def.Path -ErrorAction Stop
                $entries = foreach ($name in $key.GetValueNames()) {
                    if ($name -eq '') { continue }
                    @{ Name = $name; Command = [string]$key.GetValue($name, '', 'DoNotExpandEnvironmentNames') }
                }
            }
            else {
                if (-not (Test-Path -LiteralPath $def.Path -PathType Container)) { throw "missing: $($def.Path)" }
                $entries = foreach ($file in @(Get-ChildItem -LiteralPath $def.Path -File -Force -ErrorAction Stop)) {
                    if ($file.Name -ieq 'desktop.ini') { continue }
                    @{ Name = $file.Name; Command = $file.FullName }
                }
            }
        }
        catch {
            $skipped.Add($source)
            continue
        }
        foreach ($entry in @($entries)) {
            $bytes = Get-ApprovedBytes -ApprovedPath $def.Approved -Name $entry.Name
            $items.Add([ordered]@{
                    id         = "${source}:$($entry.Name)"
                    source     = $source
                    name       = $entry.Name
                    command    = $entry.Command
                    enabled    = [bool](Test-ApprovedEnabled $bytes)
                    can_toggle = $canToggle
                })
        }
    }
    Write-Result ([ordered]@{ status = 'ok'; items = $items; skipped_sources = $skipped })
}
