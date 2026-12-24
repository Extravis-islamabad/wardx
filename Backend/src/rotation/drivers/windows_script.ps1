# Runs on the Windows host (drivers/windows.py). One request arrives on standard input, so no
# password is ever part of a command line or of this text, which Windows may log.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object Text.UTF8Encoding $false
function Say($answer) {
    $json = ConvertTo-Json $answer -Compress -Depth 4
    [Console]::Out.WriteLine('PAMX:' + [Convert]::ToBase64String($utf8.GetBytes($json)))
}
function Is-Account([string]$owner, [string]$name) {
    @($name, ".\$name", "$env:COMPUTERNAME\$name") -contains $owner
}
function Find-Uses([string]$name) {
    $found = @(); $unread = @()
    try {
        Get-CimInstance Win32_Service | Where-Object { Is-Account $_.StartName $name } |
            ForEach-Object { $found += @{ kind = 'service'; name = $_.Name } }
    } catch { $unread += 'services' }
    try {
        Get-ScheduledTask | Where-Object {
            $_.Principal.LogonType -in 'Password', 'InteractiveOrPassword' -and
            (Is-Account $_.Principal.UserId $name)
        } | ForEach-Object { $found += @{ kind = 'task'; name = $_.TaskPath + $_.TaskName } }
    } catch { $unread += 'scheduled tasks' }
    if (Test-Path "$env:windir\System32\inetsrv\appcmd.exe") {
        try {
            Import-Module WebAdministration
            Get-ChildItem IIS:\AppPools | Where-Object {
                $_.processModel.identityType -eq 'SpecificUser' -and
                (Is-Account $_.processModel.userName $name)
            } | ForEach-Object { $found += @{ kind = 'app_pool'; name = $_.Name } }
        } catch { $unread += 'IIS application pools' }
    }
    @{ found = @($found); unread = @($unread) }
}
try {
    $ask = $utf8.GetString([Convert]::FromBase64String([Console]::In.ReadLine())) | ConvertFrom-Json
    $product = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\ProductOptions').ProductType
    if ($product -eq 'LanmanNT') { Say @{ error = 'domain_controller' }; exit }
    if ($ask.op -eq 'list') {
        $admins = @()
        try { $admins = @(Get-LocalGroupMember -SID S-1-5-32-544 | ForEach-Object { $_.SID.Value }) } catch { }
        $users = @(Get-LocalUser | Where-Object Enabled | ForEach-Object {
            @{ name = $_.Name; admin = ($admins -contains $_.SID.Value) }
        })
        Say @{ users = $users }; exit
    }
    $user = [ADSI]"WinNT://$env:COMPUTERNAME/$($ask.name),user"
    if (-not $user.Name) { Say @{ error = 'no_user' }; exit }
    $uses = Find-Uses $ask.name
    $new = @($uses.found | Where-Object { $ask.allow -notcontains "$($_.kind):$($_.name)" })
    if ($new.Count) { Say @{ error = 'in_use'; uses = $new }; exit }
    if ($null -ne $ask.old) { $user.ChangePassword($ask.old, $ask.new) } else { $user.SetPassword($ask.new) }
    Say @{ ok = $true; unread = $uses.unread }
} catch {
    $why = $_.Exception
    while ($why.InnerException) { $why = $why.InnerException }
    Say @{ error = ('{0:x8}' -f $why.HResult); text = $why.Message }
}
