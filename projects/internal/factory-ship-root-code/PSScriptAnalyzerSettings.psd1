@{
    Severity     = @('Error', 'Warning')
    ExcludeRules = @(
        # Entry scripts and build.ps1 intentionally write progress for humans.
        'PSAvoidUsingWriteHost'
    )
}
