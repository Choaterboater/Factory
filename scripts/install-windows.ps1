<#
.SYNOPSIS
  Install or update the factory on Windows (default D:\factory) and run it at every logon.

.DESCRIPTION
  1. git pull (rebase + autostash, so local agent memories and the registry survive)
  2. .venv + pip install -e .
  3. FACTORY_HOME user variable + factory init (seeds agents, migrates factory.db)
  4. Scheduled Task "Factory" at logon -> scripts\factory-service.ps1, which keeps `factory daemon` and
     `factory serve --port 8765` running hidden, logging to D:\factory\logs
  Re-run it any time to update. -Start launches the task right away.

.EXAMPLE
  pwsh -File D:\factory\scripts\install-windows.ps1 -Start
#>
param(
    [string]$Root = 'D:\factory',
    [int]$Port = 8765,
    [string]$Repo = 'https://github.com/Choaterboater/Factory.git',
    [switch]$NoPull,
    [switch]$NoTask,
    [switch]$Start
)
$ErrorActionPreference = 'Stop'
function Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

if (-not (Test-Path (Join-Path $Root '.git'))) {
    Step "cloning $Repo into $Root"
    git clone $Repo $Root
    if ($LASTEXITCODE) { throw 'git clone failed' }
} elseif (-not $NoPull) {
    Step 'git pull'
    git -C $Root pull --rebase --autostash
    if ($LASTEXITCODE) { Write-Warning 'git pull failed; continuing with the current checkout' }
}

$venv = Join-Path $Root '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python)) {
    Step "creating $venv"
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $venv } else { & python -m venv $venv }
    if ($LASTEXITCODE) { throw 'could not create the virtual environment (install Python 3.11+)' }
}
Step 'pip install -e .'
& $python -m pip install -e $Root --quiet --disable-pip-version-check
if ($LASTEXITCODE) { throw 'pip install failed' }

Step "FACTORY_HOME=$Root"
[Environment]::SetEnvironmentVariable('FACTORY_HOME', $Root, 'User')
$env:FACTORY_HOME = $Root
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
$factory = Join-Path $venv 'Scripts\factory.exe'
& $factory init
if ($LASTEXITCODE) { throw 'factory init failed' }
& $factory engines

if (-not $NoTask) {
    Step 'registering the "Factory" scheduled task (at logon, hidden)'
    $shell = (Get-Command pwsh -ErrorAction SilentlyContinue).Source
    if (-not $shell) { $shell = (Get-Command powershell).Source }
    $service = Join-Path $Root 'scripts\factory-service.ps1'
    $action = New-ScheduledTaskAction -Execute $shell -WorkingDirectory $Root `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$service`" -Root `"$Root`" -Port $Port"
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName 'Factory' -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
        -Description "Factory daemon + dashboard (http://127.0.0.1:$Port)" -Force | Out-Null
    if ($Start) {
        Stop-ScheduledTask -TaskName 'Factory' -ErrorAction SilentlyContinue
        Start-ScheduledTask -TaskName 'Factory'
        Step "started; dashboard at http://127.0.0.1:$Port (logs in $Root\logs)"
    } else {
        Step 'registered; it starts at next logon, or now with: Start-ScheduledTask -TaskName Factory'
    }
}

Write-Host ''
Write-Host "Done. Dashboard: http://127.0.0.1:$Port   Logs: $Root\logs" -ForegroundColor Green
Write-Host 'One-time logins the agents need: run `claude` once and /login, and `gh auth login` for PRs.'
