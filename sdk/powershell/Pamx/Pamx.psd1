@{
    RootModule        = 'Pamx.psm1'
    ModuleVersion     = '1.0.0'
    GUID              = '5d0a7c52-1c0b-4a8e-9d53-7a6f0d6b2e41'
    Author            = 'Extravis'
    Description       = 'Fetch passwords and keys from PAMX at run time.'
    PowerShellVersion = '5.1'
    FunctionsToExport = @('Connect-Pamx', 'Disconnect-Pamx', 'Get-PamxCredential')
    CmdletsToExport   = @()
    VariablesToExport = @()
    AliasesToExport   = @()
}
