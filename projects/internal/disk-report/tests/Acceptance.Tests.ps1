# Sentinel acceptance tests: one Describe per SPEC.md acceptance criterion, written independently
# of tests/Toolkit.Tests.ps1, plus edge-case probes (links, real permission errors, odd names).
BeforeAll {
    $script:ModulePath = Join-Path $PSScriptRoot '..' 'src' 'Toolkit.psm1'
    Import-Module $ModulePath -Force
    $script:EntryScript = Join-Path $PSScriptRoot '..' 'scripts' 'Invoke-Report.ps1'
    $script:Pwsh = (Get-Process -Id $PID).Path

    function Write-Fixture {
        param([string]$At, [int]$Size, [string]$File)
        $full = Join-Path $At $File
        New-Item -ItemType Directory -Path (Split-Path -Path $full -Parent) -Force | Out-Null
        [IO.File]::WriteAllBytes($full, [byte[]]::new($Size))
    }

    $script:Root = Join-Path $TestDrive 'acc-root'
    Write-Fixture $Root 300 (Join-Path 'big' 'a.bin')
    Write-Fixture $Root 200 (Join-Path 'big' 'nested' 'b.bin')
    Write-Fixture $Root 100 (Join-Path '.hidden' 'd.bin')
    Write-Fixture $Root 50 (Join-Path 'small' 'c.bin')
    Write-Fixture $Root 10 (Join-Path 'tie-b' 'x.bin')
    Write-Fixture $Root 10 (Join-Path 'tie-a' 'y.bin')
    New-Item -ItemType Directory -Path (Join-Path $Root 'empty') -Force | Out-Null
    Write-Fixture $Root 7 'root.txt'
    if ($IsWindows) {
        foreach ($p in (Join-Path $Root '.hidden'), (Join-Path $Root '.hidden' 'd.bin')) {
            $item = Get-Item -LiteralPath $p -Force
            $item.Attributes = $item.Attributes -bor [IO.FileAttributes]::Hidden -bor [IO.FileAttributes]::System
        }
    }
    $script:Expected = @('big', '.hidden', 'small', 'tie-a', 'tie-b', 'empty')
    $script:Rows = @(Get-DiskUsage -Path $Root)
}

Describe 'AC1 six rows in order' {
    It 'returns big, .hidden, small, tie-a, tie-b, empty' {
        $Rows.Count | Should -Be 6
        $Rows.Name | Should -Be $Expected
    }
}

Describe 'AC2 big row' {
    It 'has 500 bytes, 2 files, 0 errors and the full path' {
        $big = $Rows | Where-Object Name -EQ 'big'
        $big.Bytes | Should -Be 500
        $big.Files | Should -Be 2
        $big.Errors | Should -Be 0
        $big.Path | Should -Be ([IO.Path]::GetFullPath((Join-Path $Root 'big')))
    }
}

Describe 'AC3 hidden counted' {
    It 'counts the hidden/system folder and file' {
        ($Rows | Where-Object Name -EQ '.hidden').Bytes | Should -Be 100
        ($Rows | Where-Object Name -EQ '.hidden').Files | Should -Be 1
    }
}

Describe 'AC4 empty row' {
    It 'is all zero' {
        $e = $Rows | Where-Object Name -EQ 'empty'
        $e.Bytes | Should -Be 0
        $e.Files | Should -Be 0
        $e.Percent | Should -Be 0
    }
}

Describe 'AC5 tie-break' {
    It 'puts tie-a before tie-b' {
        [array]::IndexOf($Rows.Name, 'tie-a') | Should -BeLessThan ([array]::IndexOf($Rows.Name, 'tie-b'))
    }
    It 'breaks ties case-insensitively by name' {
        $r = Join-Path $TestDrive 'case'
        Write-Fixture $r 5 (Join-Path 'B' 'f')
        Write-Fixture $r 5 (Join-Path 'a' 'f')
        Write-Fixture $r 5 (Join-Path 'C' 'f')
        (Get-DiskUsage -Path $r).Name | Should -Be @('a', 'B', 'C')
    }
}

Describe 'AC6 percent' {
    It 'is 74.6 for big and 7.5 for small' {
        ($Rows | Where-Object Name -EQ 'big').Percent | Should -Be 74.6
        ($Rows | Where-Object Name -EQ 'small').Percent | Should -Be 7.5
    }
}

Describe 'AC7 -Top' {
    It 'returns big, .hidden with percent against all rows' {
        $top = @(Get-DiskUsage -Path $Root -Top 2)
        $top.Name | Should -Be @('big', '.hidden')
        $top[0].Percent | Should -Be 74.6
    }
    It 'returns every row when -Top exceeds the row count' {
        @(Get-DiskUsage -Path $Root -Top 10000).Count | Should -Be 6
    }
    It 'rejects -Top <Value>' -ForEach @(@{ Value = 0 }, @{ Value = 10001 }, @{ Value = -1 }) {
        { Get-DiskUsage -Path $Root -Top $Value } | Should -Throw
    }
}

Describe 'AC8 -IncludeRootFiles' {
    It 'adds a <root files> row of 7 bytes, 1 file, and big is 73.9' {
        $all = @(Get-DiskUsage -Path $Root -IncludeRootFiles)
        $all.Count | Should -Be 7
        $rf = $all | Where-Object Name -EQ '<root files>'
        $rf.Bytes | Should -Be 7
        $rf.Files | Should -Be 1
        $rf.Path | Should -Be ([IO.Path]::GetFullPath($Root))
        ($all | Where-Object Name -EQ 'big').Percent | Should -Be 73.9
        # 7 bytes sorts after the 10-byte ties and before empty
        $all.Name | Should -Be @('big', '.hidden', 'small', 'tie-a', 'tie-b', '<root files>', 'empty')
    }
}

Describe 'AC9 property order and types' {
    It 'has Name, Path, Bytes, Files, Errors, Percent with the pinned types' {
        $r = $Rows[0]
        $r.psobject.Properties.Name | Should -Be @('Name', 'Path', 'Bytes', 'Files', 'Errors', 'Percent')
        $r.Name | Should -BeOfType [string]
        $r.Path | Should -BeOfType [string]
        $r.Bytes | Should -BeOfType [long]
        $r.Files | Should -BeOfType [int]
        $r.Errors | Should -BeOfType [int]
        $r.Percent | Should -BeOfType [double]
    }
}

Describe 'AC10 brackets in path' {
    It 'treats data[1] literally' {
        $p = Join-Path $TestDrive 'data[1]'
        New-Item -ItemType Directory -Path $p -Force | Out-Null
        Write-Fixture $p 42 (Join-Path 'sub[x]' 'f.bin')
        # decoy that a wildcard match of data[1] would pick up
        Write-Fixture (Join-Path $TestDrive 'data1') 999 (Join-Path 'decoy' 'f.bin')
        $r = @(Get-DiskUsage -Path $p)
        $r.Count | Should -Be 1
        $r[0].Name | Should -Be 'sub[x]'
        $r[0].Bytes | Should -Be 42
    }
}

Describe 'AC11 bad paths throw' {
    It 'throws for a missing path' {
        { Get-DiskUsage -Path (Join-Path $TestDrive 'nope') } | Should -Throw
    }
    It 'throws for a file path' {
        { Get-DiskUsage -Path (Join-Path $Root 'root.txt') } | Should -Throw
    }
    It 'throws for an empty path' {
        { Get-DiskUsage -Path '' } | Should -Throw
    }
}

Describe 'AC12 no subfolders' {
    It 'returns zero rows without error' {
        $p = Join-Path $TestDrive 'flat'
        Write-Fixture $p 3 'only.txt'
        $r = @(Get-DiskUsage -Path $p -ErrorAction Stop)
        $r.Count | Should -Be 0
    }
}

Describe 'AC13 Format-ByteSize' {
    It 'formats <B> as <S>' -ForEach @(
        @{ B = 0; S = '0 B' }, @{ B = 1023; S = '1023 B' }, @{ B = 1024; S = '1.0 KB' },
        @{ B = 1536; S = '1.5 KB' }, @{ B = 1048576; S = '1.0 MB' }, @{ B = 1073741824; S = '1.0 GB' },
        @{ B = [long]::MaxValue; S = '8388608.0 TB' }
    ) {
        Format-ByteSize -Bytes $B | Should -Be $S
    }
    It 'accepts pipeline input' {
        @(0, 1536, 1048576 | Format-ByteSize) | Should -Be @('0 B', '1.5 KB', '1.0 MB')
    }
    It 'is invariant under fr-FR' {
        $saved = [cultureinfo]::CurrentCulture
        try {
            [cultureinfo]::CurrentCulture = 'fr-FR'
            Format-ByteSize -Bytes 1536 | Should -Be '1.5 KB'
        }
        finally { [cultureinfo]::CurrentCulture = $saved }
    }
}

Describe 'AC14 CSV export' {
    It 'writes the exact header and 6 rows with big first' {
        $csv = Join-Path $TestDrive 'ac14.csv'
        $Rows | Export-DiskUsageCsv -LiteralPath $csv
        (Get-Content -LiteralPath $csv -TotalCount 1) | Should -BeExactly '"Name","Path","Bytes","Files","Errors","Percent"'
        $in = @(Import-Csv -LiteralPath $csv)
        $in.Count | Should -Be 6
        $in[0].Name | Should -Be 'big'
        $in[0].Bytes | Should -Be '500'
        $in[0].Percent | Should -Be '74.6'
        [IO.File]::ReadAllBytes($csv)[0] | Should -Be ([byte][char]'"')   # no BOM
    }
    It 'round-trips names containing commas and apostrophes and invariant decimals under de-DE' {
        $p = Join-Path $TestDrive 'odd'
        Write-Fixture $p 3 (Join-Path "a,b'c" 'f')
        Write-Fixture $p 1 (Join-Path ("{0} {1}" -f [char]0xFC, [char]0xF1) 'f')
        $csv = Join-Path $TestDrive 'odd.csv'
        $saved = [cultureinfo]::CurrentCulture
        try {
            [cultureinfo]::CurrentCulture = 'de-DE'
            Get-DiskUsage -Path $p | Export-DiskUsageCsv -LiteralPath $csv
        }
        finally { [cultureinfo]::CurrentCulture = $saved }
        $in = @(Import-Csv -LiteralPath $csv)
        $in.Name | Should -Be @("a,b'c", ("{0} {1}" -f [char]0xFC, [char]0xF1))
        $in[0].Percent | Should -Be '75'
        $in[1].Percent | Should -Be '25'
        (Get-Content -LiteralPath $csv -Raw) | Should -Not -Match '\d,\d'
    }
    It 'overwrites an existing file' {
        $csv = Join-Path $TestDrive 'over.csv'
        Set-Content -LiteralPath $csv -Value ('x' * 5000)
        $Rows | Export-DiskUsageCsv -LiteralPath $csv
        @(Import-Csv -LiteralPath $csv).Count | Should -Be 6
    }
}

Describe 'AC15 CSV -WhatIf and missing parent' {
    It 'creates no file with -WhatIf' {
        $csv = Join-Path $TestDrive 'wi.csv'
        $Rows | Export-DiskUsageCsv -LiteralPath $csv -WhatIf
        Test-Path -LiteralPath $csv | Should -BeFalse
    }
    It 'throws when the parent folder is missing' {
        { $Rows | Export-DiskUsageCsv -LiteralPath (Join-Path $TestDrive 'no' 'such' 'x.csv') } | Should -Throw
    }
}

Describe 'AC16 read errors counted, not fatal' {
    It 'counts the error on one row, warns once and returns all rows' {
        $badPath = (Get-Item -LiteralPath (Join-Path $Root 'small')).FullName
        # Pester 6 has no implicit fallback to the real command, so add a pass-through default mock.
        Mock -ModuleName Toolkit Get-ChildItem -MockWith {
            Microsoft.PowerShell.Management\Get-ChildItem @PesterBoundParameters
        }
        Mock -ModuleName Toolkit Get-ChildItem -ParameterFilter { $LiteralPath -eq $badPath } -MockWith {
            Write-Error -Message 'Access denied (simulated)' -Category PermissionDenied -ErrorAction Continue
        }
        $warnings = $null
        $r = @(Get-DiskUsage -Path $Root -WarningVariable warnings -WarningAction SilentlyContinue 2>$null)
        $r.Count | Should -Be 6
        ($r | Where-Object Name -EQ 'small').Errors | Should -BeGreaterOrEqual 1
        ($r | Where-Object Name -EQ 'big').Errors | Should -Be 0
        ($r | Where-Object Name -EQ 'big').Bytes | Should -Be 500
        @($warnings).Count | Should -Be 1
        "$($warnings[0])" | Should -Match 'small'
    }
    It 'counts a real unreadable subfolder (Linux, chmod 000)' -Skip:($IsWindows -or (& id -u) -eq '0') {
        $p = Join-Path $TestDrive 'perm'
        Write-Fixture $p 10 (Join-Path 'locked' 'inner' 'f.bin')
        Write-Fixture $p 20 (Join-Path 'locked' 'ok.bin')
        Write-Fixture $p 5 (Join-Path 'fine' 'f.bin')
        $inner = Join-Path $p 'locked' 'inner'
        & chmod 000 $inner
        try {
            $warnings = $null
            $r = @(Get-DiskUsage -Path $p -WarningVariable warnings -WarningAction SilentlyContinue)
            $locked = $r | Where-Object Name -EQ 'locked'
            $locked.Errors | Should -BeGreaterOrEqual 1
            $locked.Bytes | Should -Be 20
            ($r | Where-Object Name -EQ 'fine').Bytes | Should -Be 5
            @($warnings).Count | Should -Be 1
        }
        finally { & chmod 755 $inner }
    }
}

Describe 'Links are not followed' {
    BeforeAll {
        $script:LinkRoot = Join-Path $TestDrive 'links'
        $script:Target = Join-Path $TestDrive 'link-target'
        Write-Fixture $Target 1000 'big.bin'
        Write-Fixture $LinkRoot 4 (Join-Path 'real' 'f.bin')
        $script:CanLink = $true
        try {
            $type = if ($IsWindows) { 'Junction' } else { 'SymbolicLink' }
            New-Item -ItemType $type -Path (Join-Path $LinkRoot 'toplink') -Target $Target -ErrorAction Stop | Out-Null
            New-Item -ItemType $type -Path (Join-Path $LinkRoot 'real' 'nestedlink') -Target $Target -ErrorAction Stop | Out-Null
        }
        catch { $script:CanLink = $false }
    }
    It 'reports a top-level link as 0 bytes and does not follow a nested link' {
        if (-not $CanLink) { Set-ItResult -Skipped -Because 'cannot create links here'; return }
        $r = @(Get-DiskUsage -Path $LinkRoot)
        ($r | Where-Object Name -EQ 'toplink').Bytes | Should -Be 0
        ($r | Where-Object Name -EQ 'toplink').Files | Should -Be 0
        ($r | Where-Object Name -EQ 'real').Bytes | Should -Be 4
        ($r | Where-Object Name -EQ 'real').Files | Should -Be 1
    }
}

Describe 'AC17 entry script' {
    It '-AsJson gives 6 objects with big first and nothing else' {
        $out = & $EntryScript -Path $Root -AsJson
        $parsed = @(($out -join "`n") | ConvertFrom-Json)
        $parsed.Count | Should -Be 6
        $parsed[0].Name | Should -Be 'big'
        $parsed[0].Bytes | Should -Be 500
        ($out -join "`n") | Should -Not -Match 'Total:'
    }
    It '-AsJson on a folder without subfolders gives an empty array' {
        $p = Join-Path $TestDrive 'flat2'
        New-Item -ItemType Directory -Path $p -Force | Out-Null
        (& $EntryScript -Path $p -AsJson) -join '' | Should -Match '^\s*\[\s*\]\s*$'
    }
    It '-CsvPath writes 6 data rows' {
        $csv = Join-Path $TestDrive 'out.csv'
        $null = & $EntryScript -Path $Root -CsvPath $csv
        Test-Path -LiteralPath $csv | Should -BeTrue
        @(Import-Csv -LiteralPath $csv).Count | Should -Be 6
    }
    It '-CsvPath -WhatIf writes nothing and prints no CSV written line' {
        $csv = Join-Path $TestDrive 'out-wi.csv'
        $out = & $EntryScript -Path $Root -CsvPath $csv -WhatIf
        Test-Path -LiteralPath $csv | Should -BeFalse
        ($out | Out-String) | Should -Not -Match 'CSV written'
    }
    It '-CsvPath on a folder without subfolders writes a header-only CSV and succeeds' {
        $p = Join-Path $TestDrive 'flat3'
        New-Item -ItemType Directory -Path $p -Force | Out-Null
        $csv = Join-Path $TestDrive 'flat3.csv'
        { $null = & $EntryScript -Path $p -CsvPath $csv } | Should -Not -Throw
        Test-Path -LiteralPath $csv | Should -BeTrue
    }
    It '-Top 2 -AsJson gives big, .hidden' {
        $parsed = @((& $EntryScript -Path $Root -Top 2 -AsJson) -join "`n" | ConvertFrom-Json)
        $parsed.Name | Should -Be @('big', '.hidden')
        $parsed[0].Percent | Should -Be 74.6
    }
}

Describe 'AC18/AC19 entry script as a process' {
    It 'exits non-zero for a missing path' {
        $null = & $Pwsh -NoProfile -File $EntryScript -Path (Join-Path $TestDrive 'does-not-exist') 2>&1
        $LASTEXITCODE | Should -Not -Be 0
    }
    It 'exits non-zero for a file path' {
        $null = & $Pwsh -NoProfile -File $EntryScript -Path (Join-Path $Root 'root.txt') 2>&1
        $LASTEXITCODE | Should -Not -Be 0
    }
    It 'prints a Total line and a Size column and exits 0' {
        $out = & $Pwsh -NoProfile -File $EntryScript -Path $Root -IncludeRootFiles
        $LASTEXITCODE | Should -Be 0
        $text = ($out -join "`n") -replace "$([char]27)\[[0-9;]*m", ''   # header may carry ANSI colour codes
        $text | Should -Match ('Total: 677 B in 6 folders under ' + [regex]::Escape([IO.Path]::GetFullPath($Root)))
        $text | Should -Match 'Name\s+Size\s+Files\s+Percent\s+Errors'
        $text | Should -Match '500 B'
    }
}
