BeforeAll {
    Import-Module (Join-Path $PSScriptRoot '..' 'src' 'Toolkit.psm1') -Force
}

Describe 'ConvertTo-Slug' {
    It 'converts <Text> to <Expected>' -ForEach @(
        @{ Text = 'Hello World!'; Expected = 'hello-world' }
        @{ Text = '  Multiple   spaces  '; Expected = 'multiple-spaces' }
        @{ Text = 'already-a-slug'; Expected = 'already-a-slug' }
        @{ Text = ''; Expected = '' }
    ) {
        ConvertTo-Slug -Text $Text | Should -Be $Expected
    }

    It 'accepts pipeline input' {
        'A B', 'C D' | ConvertTo-Slug | Should -Be @('a-b', 'c-d')
    }
}

Describe 'Get-FolderReport' {
    BeforeAll {
        $dir = Join-Path $TestDrive 'data'
        New-Item -ItemType Directory -Path (Join-Path $dir 'sub') -Force | Out-Null
        Set-Content -Path (Join-Path $dir 'a.txt') -Value 'aaaa' -NoNewline
        Set-Content -Path (Join-Path $dir 'sub' 'b.txt') -Value 'bb' -NoNewline
        Set-Content -Path (Join-Path $dir 'c.log') -Value 'c' -NoNewline
    }

    It 'counts files recursively' {
        $report = Get-FolderReport -Path $dir
        $report.Files | Should -Be 3
        $report.Bytes | Should -Be 7
    }

    It 'applies the filter and orders the largest files first' {
        $report = Get-FolderReport -Path $dir -Filter '*.txt' -Top 1
        $report.Files | Should -Be 2
        $report.Largest.Name | Should -Be 'a.txt'
    }

    It 'rejects a missing folder' {
        { Get-FolderReport -Path (Join-Path $TestDrive 'missing') } | Should -Throw
    }
}

Describe 'Invoke-Report.ps1' {
    It 'emits JSON' {
        $script = Join-Path $PSScriptRoot '..' 'scripts' 'Invoke-Report.ps1'
        $json = & $script -Path $PSScriptRoot -Filter '*.ps1' -AsJson | ConvertFrom-Json
        $json.Files | Should -BeGreaterThan 0
    }
}
