# Windows Update history through the WUA COM API (never Get-HotFix or Win32_Product). Params: {}.
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $null = Read-Params
    $session = New-Object -ComObject Microsoft.Update.Session
    $searcher = $session.CreateUpdateSearcher()
    $count = [int]$searcher.GetTotalHistoryCount()
    $history = if ($count -gt 0) { @($searcher.QueryHistory(0, $count)) } else { @() }

    $resultMap = @{ 0 = 'not_started'; 1 = 'in_progress'; 2 = 'succeeded'; 3 = 'succeeded_with_errors'; 4 = 'failed'; 5 = 'aborted' }
    $opMap = @{ 1 = 'install'; 2 = 'uninstall' }
    $inv = [cultureinfo]::InvariantCulture
    $items = [System.Collections.Generic.List[object]]::new()
    foreach ($h in $history) {
        $code = [int]$h.ResultCode
        $op = [int]$h.Operation
        $updateId = $null
        try { $updateId = [string]$h.UpdateIdentity.UpdateID } catch { $updateId = $null }
        $items.Add([ordered]@{
                date                  = ([datetime]$h.Date).ToString('yyyy-MM-ddTHH:mm:ss', $inv)
                title                 = [string]$h.Title
                operation             = if ($opMap.ContainsKey($op)) { $opMap[$op] } else { 'other' }
                result                = if ($resultMap.ContainsKey($code)) { $resultMap[$code] } else { "code_$code" }
                hresult               = [int]$h.HResult
                update_id             = $updateId
                client_application_id = [string]$h.ClientApplicationID
            })
    }
    Write-Result ([ordered]@{ status = 'ok'; items = $items })
}
