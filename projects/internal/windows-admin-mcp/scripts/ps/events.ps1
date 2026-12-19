# Query one event log. Params: {log, levels[], since_hours, until (ISO UTC), ids[]?, provider?, max_events}.
# Probes the log with -ListLog first, because an unreadable log otherwise looks like "no events".
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $p = Read-Params
    $log = [string]$p['log']

    try {
        $null = Get-WinEvent -ListLog $log -ErrorAction Stop
    }
    catch {
        if ((Test-AccessDenied $_.Exception) -or $_.FullyQualifiedErrorId -like 'LogInfoNoAccess*') {
            Write-Failure 'access_denied' "Access to the '$log' event log is denied (run elevated to read it)."
        }
        else {
            Write-Failure 'not_found' "Event log '$log' was not found."
        }
        return
    }

    $levelMap = @{ critical = @(1); error = @(2); warning = @(3); information = @(0, 4) }
    $levels = [System.Collections.Generic.List[int]]::new()
    foreach ($name in @($p['levels'])) {
        if ($levelMap.ContainsKey([string]$name)) { foreach ($n in $levelMap[[string]$name]) { $levels.Add($n) } }
    }
    $until = [datetime]::Parse([string]$p['until'], [cultureinfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::AdjustToUniversal -bor [Globalization.DateTimeStyles]::AssumeUniversal)
    $since = $until.AddHours(-[double]$p['since_hours'])

    $filter = @{ LogName = $log; StartTime = $since.ToLocalTime(); EndTime = $until.ToLocalTime() }
    if ($levels.Count -gt 0) { $filter['Level'] = [int[]]$levels.ToArray() }
    if ($p['ids']) { $filter['Id'] = [int[]]@($p['ids']) }
    if ($p['provider']) { $filter['ProviderName'] = [string]$p['provider'] }

    $events = @()
    try {
        $events = @(Get-WinEvent -FilterHashtable $filter -MaxEvents ([int]$p['max_events']) -ErrorAction Stop)
    }
    catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
    }

    $levelNames = @{ 0 = 'information'; 1 = 'critical'; 2 = 'error'; 3 = 'warning'; 4 = 'information'; 5 = 'verbose' }
    $items = [System.Collections.Generic.List[object]]::new()
    foreach ($e in $events) {
        $message = $null
        try { $message = $e.Message } catch { $message = $null }
        $lvl = [int]$e.Level
        $items.Add([ordered]@{
                time_created = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ', [cultureinfo]::InvariantCulture)
                id           = [int]$e.Id
                level        = if ($levelNames.ContainsKey($lvl)) { $levelNames[$lvl] } else { 'information' }
                provider     = [string]$e.ProviderName
                record_id    = [long]$e.RecordId
                message      = if ($null -eq $message) { '' } else { [string]$message }
            })
    }
    Write-Result ([ordered]@{ status = 'ok'; items = $items })
}
