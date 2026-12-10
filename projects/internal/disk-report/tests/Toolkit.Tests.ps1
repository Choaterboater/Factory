BeforeAll {
    Import-Module (Join-Path $PSScriptRoot '..' 'src' 'Toolkit.psm1') -Force
    $script:EntryScript = Join-Path $PSScriptRoot '..' 'scripts' 'Invoke-Report.ps1'

    function Write-TestFile {
        param([string]$Path, [int]$Size)
        New-Item -ItemType Directory -Path (Split-Path -Path $Path -Parent) -Force | Out-Null
        [IO.File]::WriteAllBytes($Path, [byte[]]::new($Size))
    }

    $script:Root = Join-Path $TestDrive 'root'
    Write-TestFile (Join-Path $Root 'big' 'a.bin') 300
    Write-TestFile (Join-Path $Root 'big' 'nested' 'b.bin') 200
    Write-TestFile (Join-Path $Root '.hidden' 'd.bin') 100
    Write-TestFile (Join-Path $Root 'small' 'c.bin') 50
    Write-TestFile (Join-Path $Root 'tie-b' 'x.bin') 10
    Write-TestFile (Join-Path $Root 'tie-a' 'y.bin') 10
    New-Item -ItemType Directory -Path (Join-Path $Root 'empty') -Force | Out-Null
    Write-TestFile (Join-Path $Root 'root.txt') 7
    if ($IsWindows) {
        $hiddenDir = Get-Item -LiteralPath (Join-Path $Root '.hidden') -Force
        $hiddenDir.Attributes = $hiddenDir.Attributes -bor [IO.FileAttributes]::Hidden
        $hiddenFile = Get-Item -LiteralPath (Join-Path $Root '.hidden' 'd.bin') -Force
        $hiddenFile.Attributes = $hiddenFile.Attributes -bor [IO.FileAttributes]::Hidden
    }
}

Describe 'Format-ByteSize' {
    It 'formats <Bytes> as <Expected>' -ForEach @(
        @{ Bytes = 0; Expected = '0 B' }
        @{ Bytes = 1023; Expected = '1023 B' }
        @{ Bytes = 1024; Expected = '1.0 KB' }
        @{ Bytes = 1536; Expected = '1.5 KB' }
        @{ Bytes = 1048576; Expected = '1.0 MB' }
        @{ Bytes = 1073741824; Expected = '1.0 GB' }
        @{ Bytes = 1099511627776; Expected = '1.0 TB' }
        @{ Bytes = 2251799813685248; Expected = '2048.0 TB' }
    ) {
        Format-ByteSize -Bytes $Bytes | Should -Be $Expected
    }

    It 'accepts pipeline input' {
        1024, 0 | Format-ByteSize | Should -Be @('1.0 KB', '0 B')
    }

    It 'uses the invariant culture' {
        $saved = [cultureinfo]::CurrentCulture
        try {
            [cultureinfo]::CurrentCulture = 'de-DE'
            Format-ByteSize -Bytes 1536 | Should -Be '1.5 KB'
        }
        finally { [cultureinfo]::CurrentCulture = $saved }
    }

    It 'rejects negative values' {
        { Format-ByteSize -Bytes -1 } | Should -Throw
    }
}

Describe 'Get-DiskUsage' {
    BeforeAll {
        $script:Rows = @(Get-DiskUsage -Path $Root)
        function Get-Row([object[]]$Rows, [string]$Name) { $Rows | Where-Object Name -EQ $Name }
    }

    It 'returns every top-level folder, largest first' {
        $Rows.Count | Should -Be 6
        $Rows.Name | Should -Be @('big', '.hidden', 'small', 'tie-a', 'tie-b', 'empty')
    }

    It 'measures folders recursively with full paths' {
        $big = Get-Row $Rows 'big'
        $big.Bytes | Should -Be 500
        $big.Files | Should -Be 2
        $big.Errors | Should -Be 0
        $big.Path | Should -Be (Get-Item -LiteralPath (Join-Path $Root 'big')).FullName
    }

    It 'counts hidden folders and files' {
        (Get-Row $Rows '.hidden').Bytes | Should -Be 100
        (Get-Row $Rows '.hidden').Files | Should -Be 1
    }

    It 'reports an empty folder as zero' {
        $empty = Get-Row $Rows 'empty'
        $empty.Bytes | Should -Be 0
        $empty.Files | Should -Be 0
        $empty.Percent | Should -Be 0
    }

    It 'breaks size ties by name' {
        [array]::IndexOf($Rows.Name, 'tie-a') | Should -BeLessThan ([array]::IndexOf($Rows.Name, 'tie-b'))
    }

    It 'computes percent of the total' {
        (Get-Row $Rows 'big').Percent | Should -Be 74.6
        (Get-Row $Rows 'small').Percent | Should -Be 7.5
    }

    It 'limits rows with -Top but keeps percent relative to all rows' {
        $top = @(Get-DiskUsage -Path $Root -Top 2)
        $top.Name | Should -Be @('big', '.hidden')
        $top[0].Percent | Should -Be 74.6
    }

    It 'adds a root files row with -IncludeRootFiles' {
        $withRoot = @(Get-DiskUsage -Path $Root -IncludeRootFiles)
        $withRoot.Count | Should -Be 7
        $rootRow = Get-Row $withRoot '<root files>'
        $rootRow.Bytes | Should -Be 7
        $rootRow.Files | Should -Be 1
        $rootRow.Path | Should -Be (Get-Item -LiteralPath $Root).FullName
        (Get-Row $withRoot 'big').Percent | Should -Be 73.9
    }

    It 'returns typed properties in a fixed order' {
        $Rows[0].PSObject.Properties.Name | Should -Be @('Name', 'Path', 'Bytes', 'Files', 'Errors', 'Percent')
        $Rows[0].Bytes | Should -BeOfType [long]
        $Rows[0].Files | Should -BeOfType [int]
        $Rows[0].Errors | Should -BeOfType [int]
        $Rows[0].Percent | Should -BeOfType [double]
    }

    It 'treats paths with brackets literally' {
        $bracket = Join-Path $TestDrive 'data[1]'
        Write-TestFile (Join-Path $bracket 'sub[a]' 'f.bin') 42
        $result = @(Get-DiskUsage -Path $bracket)
        $result.Count | Should -Be 1
        $result[0].Name | Should -Be 'sub[a]'
        $result[0].Bytes | Should -Be 42
    }

    It 'throws for a missing path' {
        { Get-DiskUsage -Path (Join-Path $TestDrive 'missing') } | Should -Throw
    }

    It 'throws for a file path' {
        { Get-DiskUsage -Path (Join-Path $Root 'root.txt') } | Should -Throw
    }

    It 'returns nothing for a folder without subfolders' {
        $flat = Join-Path $TestDrive 'flat'
        Write-TestFile (Join-Path $flat 'only.txt') 5
        @(Get-DiskUsage -Path $flat).Count | Should -Be 0
    }

    It 'does not follow a top-level link' {
        $linkRoot = Join-Path $TestDrive 'links'
        Write-TestFile (Join-Path $linkRoot 'real' 'r.bin') 64
        $link = Join-Path $linkRoot 'alias'
        try {
            $type = if ($IsWindows) { 'Junction' } else { 'SymbolicLink' }
            New-Item -ItemType $type -Path $link -Target (Join-Path $linkRoot 'real') -ErrorAction Stop | Out-Null
        }
        catch {
            Set-ItResult -Skipped -Because "cannot create a link here: $_"
            return
        }
        $result = @(Get-DiskUsage -Path $linkRoot)
        $result.Name | Should -Be @('real', 'alias')
        $result[1].Bytes | Should -Be 0
        $result[1].Files | Should -Be 0
        $result[0].Percent | Should -Be 100
    }

    It 'counts read errors per row, warns and continues' {
        # Default mock passes through to the real cmdlet (Pester 6 requires one when filters don't match).
        Mock Get-ChildItem -ModuleName Toolkit -MockWith { Microsoft.PowerShell.Management\Get-ChildItem @PesterBoundParameters }
        Mock Get-ChildItem -ModuleName Toolkit -ParameterFilter { $Recurse -and $LiteralPath -like '*small' } -MockWith {
            Write-Error -Message 'Access to the path is denied.' -Category PermissionDenied -ErrorAction Continue
        }
        $warnings = $null
        $result = @(Get-DiskUsage -Path $Root -WarningVariable warnings -WarningAction SilentlyContinue)
        $result.Count | Should -Be 6
        $small = $result | Where-Object Name -EQ 'small'
        $small.Errors | Should -BeGreaterOrEqual 1
        $small.Bytes | Should -Be 0
        ($result | Where-Object Name -EQ 'big').Bytes | Should -Be 500
        @($warnings).Count | Should -Be 1
        "$($warnings[0])" | Should -BeLike '*small*'
    }
}

Describe 'Export-DiskUsageCsv' {
    BeforeAll {
        $script:Rows = @(Get-DiskUsage -Path $Root)
    }

    It 'writes the expected header and rows' {
        $csv = Join-Path $TestDrive 'usage.csv'
        $Rows | Export-DiskUsageCsv -LiteralPath $csv
        (Get-Content -LiteralPath $csv -TotalCount 1) | Should -Be '"Name","Path","Bytes","Files","Errors","Percent"'
        $imported = @(Import-Csv -LiteralPath $csv)
        $imported.Count | Should -Be 6
        $imported[0].Name | Should -Be 'big'
        $imported[0].Bytes | Should -Be '500'
        $imported[0].Percent | Should -Be '74.6'
    }

    It 'writes UTF-8 without BOM and overwrites an existing file' {
        $csv = Join-Path $TestDrive 'overwrite.csv'
        Set-Content -LiteralPath $csv -Value 'old content that is longer than nothing'
        Export-DiskUsageCsv -InputObject $Rows -LiteralPath $csv
        $bytes = [IO.File]::ReadAllBytes($csv)
        $bytes[0] | Should -Be ([byte][char]'"')
        @(Import-Csv -LiteralPath $csv).Count | Should -Be 6
    }

    It 'writes invariant numbers under another culture' {
        $saved = [cultureinfo]::CurrentCulture
        try {
            [cultureinfo]::CurrentCulture = 'de-DE'
            $csv = Join-Path $TestDrive 'culture.csv'
            $Rows | Export-DiskUsageCsv -LiteralPath $csv
            (Get-Content -LiteralPath $csv)[1] | Should -BeLike '*"74.6"'
        }
        finally { [cultureinfo]::CurrentCulture = $saved }
    }

    It 'writes only the header for no rows' {
        $csv = Join-Path $TestDrive 'empty.csv'
        Export-DiskUsageCsv -InputObject @() -LiteralPath $csv
        Get-Content -LiteralPath $csv | Should -Be '"Name","Path","Bytes","Files","Errors","Percent"'
    }

    It 'creates no file with -WhatIf' {
        $csv = Join-Path $TestDrive 'whatif.csv'
        $Rows | Export-DiskUsageCsv -LiteralPath $csv -WhatIf
        Test-Path -LiteralPath $csv | Should -BeFalse
    }

    It 'throws when the parent folder does not exist' {
        $csv = Join-Path $TestDrive 'no-such-dir' 'usage.csv'
        { $Rows | Export-DiskUsageCsv -LiteralPath $csv } | Should -Throw
    }
}

Describe 'Invoke-Report.ps1' {
    It 'emits only JSON with -AsJson' {
        $json = (& $EntryScript -Path $Root -AsJson) -join [Environment]::NewLine
        $data = ConvertFrom-Json -InputObject $json -NoEnumerate
        $data.Count | Should -Be 6
        $data[0].PSObject.Properties.Name | Should -Contain 'Name'
        $data[0].Name | Should -Be 'big'
        $data[0].Bytes | Should -Be 500
    }

    It 'emits a JSON array even for a single row' {
        $json = (& $EntryScript -Path $Root -Top 1 -AsJson) -join [Environment]::NewLine
        $json.TrimStart() | Should -BeLike '`[*'
        $data = ConvertFrom-Json -InputObject $json -NoEnumerate
        $data.Count | Should -Be 1
        $data[0].Name | Should -Be 'big'
    }

    It 'emits an empty JSON array for a folder without subfolders' {
        $flat = Join-Path $TestDrive 'flat-json'
        New-Item -ItemType Directory -Path $flat | Out-Null
        Set-Content -LiteralPath (Join-Path $flat 'f.txt') -Value 'x'
        $json = (& $EntryScript -Path $flat -AsJson) -join [Environment]::NewLine
        $json.Trim() | Should -Be '[]'
    }

    It 'writes a header-only CSV for a folder without subfolders' {
        $flat = Join-Path $TestDrive 'flat-csv'
        New-Item -ItemType Directory -Path $flat | Out-Null
        $csv = Join-Path $TestDrive 'flat.csv'
        { & $EntryScript -Path $flat -CsvPath $csv | Out-Null } | Should -Not -Throw
        Test-Path -LiteralPath $csv | Should -BeTrue
        @(Get-Content -LiteralPath $csv).Count | Should -Be 1
    }

    It 'writes a CSV with -CsvPath' {
        $csv = Join-Path $TestDrive 'out.csv'
        & $EntryScript -Path $Root -AsJson -CsvPath $csv | Out-Null
        @(Import-Csv -LiteralPath $csv).Count | Should -Be 6
    }

    It 'passes -WhatIf through to the CSV export' {
        $csv = Join-Path $TestDrive 'script-whatif.csv'
        $out = & $EntryScript -Path $Root -CsvPath $csv -WhatIf 6>&1 | Out-String
        Test-Path -LiteralPath $csv | Should -BeFalse
        $out | Should -Not -BeLike '*CSV written*'
    }

    It 'prints a Total line and a Size column by default' {
        $csv = Join-Path $TestDrive 'table.csv'
        $out = & $EntryScript -Path $Root -Top 3 -CsvPath $csv | Out-String
        $out | Should -BeLike "*Total: 670 B in 6 folders under *"
        $out | Should -BeLike '*Size*'
        $out | Should -BeLike '*500 B*'
        $out | Should -Not -BeLike '*tie-a*'
        $out | Should -BeLike '*CSV written:*table.csv*'
    }

    It 'exits non-zero for an invalid path' {
        $pwsh = Join-Path $PSHOME ($IsWindows ? 'pwsh.exe' : 'pwsh')
        & $pwsh -NoProfile -File $EntryScript -Path (Join-Path $TestDrive 'does-not-exist') 2>&1 | Out-Null
        $LASTEXITCODE | Should -Not -Be 0
    }
}
