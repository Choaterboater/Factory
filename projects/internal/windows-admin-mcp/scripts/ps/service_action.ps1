# Start, stop or restart one service (no -Force). Params: {action, target, dry_run}.
# Returns {status:"ok", before, after}; with dry_run nothing changes and "after" is the state it would set.
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $p = Read-Params
    $action = [string]$p['action']
    $name = [string]$p['target']
    $wanted = @{ start_service = 'running'; stop_service = 'stopped'; restart_service = 'running' }
    if (-not $wanted.ContainsKey($action)) { Write-Failure 'unsupported' "Unknown action '$action'."; return }
    if ($name -match '[\*\?\[\]]' -or [string]::IsNullOrWhiteSpace($name)) {
        Write-Failure 'not_found' "Service '$name' was not found."; return
    }

    $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
    if ($null -eq $svc) { Write-Failure 'not_found' "Service '$name' was not found."; return }
    $before = ([string]$svc.Status).ToLowerInvariant()

    if ([bool]$p['dry_run']) {
        Write-Result ([ordered]@{ status = 'ok'; target = $svc.Name; before = $before; after = $wanted[$action] })
        return
    }

    try {
        switch ($action) {
            'start_service' { Start-Service -Name $svc.Name -ErrorAction Stop }
            'stop_service' { Stop-Service -Name $svc.Name -ErrorAction Stop }
            'restart_service' { Restart-Service -Name $svc.Name -ErrorAction Stop }
        }
    }
    catch {
        if (Test-AccessDenied $_.Exception) {
            Write-Failure 'access_denied' "Access denied changing service '$($svc.Name)' (run elevated)."
            return
        }
        throw
    }
    $after = ([string](Get-Service -Name $svc.Name).Status).ToLowerInvariant()
    Write-Result ([ordered]@{ status = 'ok'; target = $svc.Name; before = $before; after = $after })
}
