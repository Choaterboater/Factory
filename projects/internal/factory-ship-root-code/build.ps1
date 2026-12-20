#Requires -Version 7.2
<#
.SYNOPSIS
    Task runner for factory-ship-root-code.
.EXAMPLE
    ./build.ps1 -Task Install   # Pester 5 + PSScriptAnalyzer for the current user
    ./build.ps1 -Task Build     # parse every script and run PSScriptAnalyzer
    ./build.ps1 -Task Test      # Pester 5
    ./build.ps1                 # Build + Test
#>
[CmdletBinding()]
param(
    [ValidateSet('Install', 'Build', 'Test', 'All')]
    [string]$Task = 'All'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = $PSScriptRoot

function Install-Dependency {
    $required = @{ Pester = '5.5.0'; PSScriptAnalyzer = '1.21.0' }
    foreach ($name in $required.Keys) {
        $have = Get-Module -ListAvailable -Name $name |
            Where-Object { $_.Version -ge [version]$required[$name] } |
            Select-Object -First 1
        if ($have) {
            Write-Host "$name $($have.Version) already installed"
            continue
        }
        Write-Host "Installing $name >= $($required[$name])"
        Install-Module -Name $name -MinimumVersion $required[$name] -Scope CurrentUser `
            -Force -SkipPublisherCheck -AllowClobber -Repository PSGallery
    }
}

function Invoke-Build {
    $files = Get-ChildItem -Path $root -Recurse -Include *.ps1, *.psm1, *.psd1 -File |
        Where-Object { $_.FullName -notmatch '[\\/](node_modules|\.git)[\\/]' }
    $failed = $false
    foreach ($file in $files) {
        $tokens = $null; $errors = $null
        [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors) | Out-Null
        foreach ($e in $errors) {
            Write-Host "$($file.Name):$($e.Extent.StartLineNumber): $($e.Message)" -ForegroundColor Red
            $failed = $true
        }
    }
    if ($failed) { throw 'Syntax errors found' }
    Write-Host "Parsed $($files.Count) files OK"

    if (Get-Module -ListAvailable -Name PSScriptAnalyzer) {
        Import-Module PSScriptAnalyzer
        $settings = Join-Path $root 'PSScriptAnalyzerSettings.psd1'
        $issues = foreach ($dir in 'src', 'scripts', 'tests') {
            Invoke-ScriptAnalyzer -Path (Join-Path $root $dir) -Recurse -Settings $settings
        }
        $issues | Format-Table -AutoSize | Out-String | Write-Host
        if ($issues | Where-Object Severity -in 'Error', 'Warning') { throw 'PSScriptAnalyzer found issues' }
        Write-Host 'PSScriptAnalyzer: clean'
    }
    else {
        Write-Warning 'PSScriptAnalyzer not installed; run ./build.ps1 -Task Install'
    }
}

function Invoke-Test {
    $pester = Get-Module -ListAvailable -Name Pester | Where-Object { $_.Version -ge [version]'5.5.0' } |
        Sort-Object Version -Descending | Select-Object -First 1
    if (-not $pester) { throw 'Pester 5 is required; run ./build.ps1 -Task Install' }
    Import-Module $pester -Force
    $config = New-PesterConfiguration
    $config.Run.Path = Join-Path $root 'tests'
    $config.Run.Exit = $false
    $config.Run.PassThru = $true
    $config.Output.Verbosity = 'Detailed'
    $config.TestResult.Enabled = $true
    $config.TestResult.OutputPath = Join-Path $root 'testResults.xml'
    $result = Invoke-Pester -Configuration $config
    if ($result.FailedCount -gt 0 -or $result.Result -ne 'Passed') { throw "Pester: $($result.FailedCount) failed" }
}

switch ($Task) {
    'Install' { Install-Dependency }
    'Build' { Invoke-Build }
    'Test' { Invoke-Test }
    'All' { Invoke-Build; Invoke-Test }
}
