# Enable or disable one startup item by writing its StartupApproved REG_BINARY value.
# Params: {action, target ("<source>:<name>"), enabled, dry_run}. Returns {status:"ok", before, after}.
. "$PSScriptRoot/_common.ps1"

Invoke-Main {
    $p = Read-Params
    $target = [string]$p['target']
    $enabled = [bool]$p['enabled']
    $sep = $target.IndexOf(':')
    if ($sep -lt 1) { Write-Failure 'not_found' "Startup item '$target' was not found."; return }
    $source = $target.Substring(0, $sep)
    $name = $target.Substring($sep + 1)

    $sources = ConvertTo-StartupSourceTable
    if (-not $sources.Contains($source)) { Write-Failure 'not_found' "Unknown startup source '$source'."; return }
    $def = $sources[$source]
    if (-not $def.Approved) {
        Write-Failure 'unsupported' "Items in $source run once and cannot be enabled or disabled."; return
    }

    $exists = $false
    if ($def.Kind -eq 'reg') {
        $key = Get-Item -LiteralPath $def.Path -ErrorAction SilentlyContinue
        $exists = ($null -ne $key) -and ($key.GetValueNames() -contains $name)
    }
    else {
        $exists = ($name -notmatch '[\\/]') -and (Test-Path -LiteralPath (Join-Path $def.Path $name) -PathType Leaf)
    }
    if (-not $exists) { Write-Failure 'not_found' "Startup item '$target' was not found."; return }

    $state = { param($b) if (Test-ApprovedEnabled $b) { 'enabled' } else { 'disabled' } }
    $before = & $state (Get-ApprovedBytes -ApprovedPath $def.Approved -Name $name)
    $wanted = if ($enabled) { 'enabled' } else { 'disabled' }
    if ([bool]$p['dry_run']) {
        Write-Result ([ordered]@{ status = 'ok'; target = $target; before = $before; after = $wanted })
        return
    }

    if ($enabled) {
        $bytes = [byte[]]::new(12)
        $bytes[0] = 2
    }
    else {
        $bytes = [byte[]](@(3, 0, 0, 0) + [BitConverter]::GetBytes([long][datetime]::UtcNow.ToFileTimeUtc()))
    }
    try {
        if (-not (Test-Path -LiteralPath $def.Approved)) { $null = New-Item -Path $def.Approved -Force }
        $null = New-ItemProperty -LiteralPath $def.Approved -Name $name -PropertyType Binary -Value $bytes -Force
    }
    catch {
        if (Test-AccessDenied $_.Exception) {
            Write-Failure 'access_denied' "Access denied writing $($def.Approved) (HKLM needs an elevated session)."
            return
        }
        throw
    }
    $after = & $state (Get-ApprovedBytes -ApprovedPath $def.Approved -Name $name)
    Write-Result ([ordered]@{ status = 'ok'; target = $target; before = $before; after = $after })
}
