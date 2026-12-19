# Shared set-up for every windows-admin-mcp back-end script.
# Contract: parameters arrive as ONE JSON object on stdin; the script writes exactly ONE JSON
# envelope line to stdout: {"status":"ok","items":[...]} or {"status":"<code>","message":"..."}.
# Codes: ok, access_denied, not_found, unsupported, error.  Nothing else may reach stdout.

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$WarningPreference = 'SilentlyContinue'
$InformationPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$VerbosePreference = 'SilentlyContinue'
if (Get-Variable -Name PSStyle -ErrorAction SilentlyContinue) { $PSStyle.OutputRendering = 'PlainText' }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)

function Read-Params {
    # Read the single JSON parameter object from stdin (empty stdin -> empty hashtable).
    [OutputType([hashtable])]
    param()
    $raw = [Console]::In.ReadToEnd()
    if ([string]::IsNullOrWhiteSpace($raw)) { return @{} }
    $parsed = $raw | ConvertFrom-Json -AsHashtable
    if ($parsed -isnot [hashtable]) { throw 'Parameters must be a JSON object.' }
    $parsed
}

function Write-Result {
    # Write one compressed JSON line to stdout.
    param([Parameter(Mandatory)]$InputObject)
    [Console]::Out.WriteLine((ConvertTo-Json -InputObject $InputObject -Depth 6 -Compress))
    [Console]::Out.Flush()
}

function Write-Failure {
    param([Parameter(Mandatory)][string]$Status, [Parameter(Mandatory)][string]$Message)
    Write-Result ([ordered]@{ status = $Status; message = $Message })
}

function Test-AccessDenied {
    # True when an exception (or any inner exception) means "access denied".
    param($Exception)
    $e = $Exception
    while ($null -ne $e) {
        if ($e -is [UnauthorizedAccessException] -or $e -is [Security.SecurityException]) { return $true }
        if ($e -is [ComponentModel.Win32Exception] -and $e.NativeErrorCode -eq 5) { return $true }
        if ($e.HResult -eq -2147024891) { return $true }   # 0x80070005 E_ACCESSDENIED
        $e = $e.InnerException
    }
    $false
}

function Invoke-Main {
    # Run the script body; turn any uncaught error into an envelope instead of a stack trace.
    param([Parameter(Mandatory)][scriptblock]$Body)
    try {
        & $Body
    }
    catch {
        $status = if (Test-AccessDenied $_.Exception) { 'access_denied' } else { 'error' }
        Write-Failure $status ([string]$_.Exception.Message)
    }
}

function ConvertTo-StartupSourceTable {
    # The startup sources of spec F4: where items live, where their enabled state lives.
    [OutputType([System.Collections.Specialized.OrderedDictionary])]
    param()
    $cv = 'Software\Microsoft\Windows\CurrentVersion'
    $approved = "$cv\Explorer\StartupApproved"
    [ordered]@{
        HKCU_Run       = @{ Kind = 'reg'; Path = "HKCU:\$cv\Run"; Approved = "HKCU:\$approved\Run" }
        HKLM_Run       = @{ Kind = 'reg'; Path = "HKLM:\$cv\Run"; Approved = "HKLM:\$approved\Run" }
        HKLM_Run32     = @{ Kind = 'reg'; Path = 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run'; Approved = "HKLM:\$approved\Run32" }
        HKCU_RunOnce   = @{ Kind = 'reg'; Path = "HKCU:\$cv\RunOnce"; Approved = $null }
        HKLM_RunOnce   = @{ Kind = 'reg'; Path = "HKLM:\$cv\RunOnce"; Approved = $null }
        Startup_User   = @{ Kind = 'dir'; Path = (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'); Approved = "HKCU:\$approved\StartupFolder" }
        Startup_Common = @{ Kind = 'dir'; Path = (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\StartUp'); Approved = "HKLM:\$approved\StartupFolder" }
    }
}

function Get-ApprovedBytes {
    # The StartupApproved REG_BINARY value for one item, or $null when there is none.
    param([string]$ApprovedPath, [string]$Name)
    if (-not $ApprovedPath) { return $null }
    $key = Get-Item -LiteralPath $ApprovedPath -ErrorAction SilentlyContinue
    if ($null -eq $key) { return $null }
    $value = $key.GetValue($Name, $null)
    if ($value -is [byte[]] -and $value.Length -gt 0) { return , $value }
    $null
}

function Test-ApprovedEnabled {
    # No value -> enabled; otherwise an even first byte is enabled and an odd one disabled.
    param($Bytes)
    if ($null -eq $Bytes -or $Bytes.Length -eq 0) { return $true }
    ($Bytes[0] % 2) -eq 0
}
