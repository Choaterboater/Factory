<#
.SYNOPSIS
  Keeps `factory daemon` and `factory serve` running in the background (hidden), restarting either one
  if it exits. The Scheduled Task created by install-windows.ps1 runs this at logon.
#>
param(
    [string]$Root = 'D:\factory',
    [int]$Port = 8765
)
$ErrorActionPreference = 'Stop'
$env:FACTORY_HOME = $Root
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
# Secrets the agents need (GH_TOKEN for pull requests, API keys): KEY=VALUE lines in <Root>\.env, never in git.
$envFile = Join-Path $Root '.env'
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            Set-Item -Path "env:$($Matches[1])" -Value $Matches[2].Trim('"', "'")
        }
    }
}
$factory = Join-Path $Root '.venv\Scripts\factory.exe'
$logs = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null

$services = @{
    daemon = @('daemon')
    serve  = @('serve', '--host', '127.0.0.1', '--port', "$Port")
}
$procs = @{}

function Start-FactoryService([string]$name) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $p = Start-Process -FilePath $factory -ArgumentList $services[$name] -WorkingDirectory $Root -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs "$name-$stamp.log") `
        -RedirectStandardError (Join-Path $logs "$name-$stamp.err.log") -PassThru
    Add-Content -Path (Join-Path $logs 'service.log') -Value "$(Get-Date -Format s) started $name (pid $($p.Id))"
    return $p
}

foreach ($name in $services.Keys) { $procs[$name] = Start-FactoryService $name }
while ($true) {
    Start-Sleep -Seconds 15
    foreach ($name in @($procs.Keys)) {
        if ($procs[$name].HasExited) {
            Add-Content -Path (Join-Path $logs 'service.log') -Value "$(Get-Date -Format s) $name exited ($($procs[$name].ExitCode)); restarting"
            Start-Sleep -Seconds 15
            $procs[$name] = Start-FactoryService $name
        }
    }
}
