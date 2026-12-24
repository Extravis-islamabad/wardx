# Runs on the Windows host (drivers/windows.py). One request arrives on standard input, so no
# password is ever part of a command line or of this text, which Windows may log.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object Text.UTF8Encoding $false
function Say($answer) {
    $json = ConvertTo-Json $answer -Compress -Depth 4
    [Console]::Out.WriteLine('PAMX:' + [Convert]::ToBase64String($utf8.GetBytes($json)))
}
function Why($failure) {
    $why = $failure.Exception
    while ($why.InnerException) { $why = $why.InnerException }
    $why
}
# The account's full name and every way this host may write it. A domain account is looked up
# through Windows, so another domain's account of the same name is never taken for it.
function Names-Of([string]$name, [string]$domain) {
    $asked = if (-not $domain) { "$env:COMPUTERNAME\$name" }
        elseif ($name -match '[\\@]') { $name } else { "$domain\$name" }
    $sid = (New-Object Security.Principal.NTAccount($asked)).Translate([Security.Principal.SecurityIdentifier])
    $full = $sid.Translate([Security.Principal.NTAccount]).Value
    $short = $full.Split('\')[-1]
    $names = @($full, $asked, $sid.Value)
    if ($domain) { $names += "$domain\$short", "$short@$domain" } else { $names += $short, ".\$short" }
    @{ full = $full; names = $names }
}
function Find-Uses($names) {
    $found = @(); $unread = @()
    try {
        Get-CimInstance Win32_Service | Where-Object { $names -contains $_.StartName } |
            ForEach-Object { $found += @{ kind = 'service'; name = $_.Name } }
    } catch { $unread += 'services' }
    try {
        # A task shows its user without the domain; its XML has the whole identity.
        Get-ScheduledTask | Where-Object {
            $_.Principal.LogonType -in 'Password', 'InteractiveOrPassword' -and
            $names -contains ([xml](Export-ScheduledTask -TaskName $_.TaskName -TaskPath $_.TaskPath)).Task.Principals.Principal.UserId
        } | ForEach-Object { $found += @{ kind = 'task'; name = $_.TaskPath + $_.TaskName } }
    } catch { $unread += 'scheduled tasks' }
    if (Test-Path "$env:windir\System32\inetsrv\appcmd.exe") {
        try {
            Import-Module WebAdministration
            Get-ChildItem IIS:\AppPools | Where-Object {
                $_.processModel.identityType -eq 'SpecificUser' -and
                $names -contains $_.processModel.userName
            } | ForEach-Object { $found += @{ kind = 'app_pool'; name = $_.Name } }
        } catch { $unread += 'IIS application pools' }
    }
    @{ found = @($found); unread = @($unread) }
}
# Give one service, task or pool of the account its new password.
function Update-Use($ask, $who) {
    $there = (Find-Uses $who.names).found | Where-Object { $_.kind -eq $ask.kind -and $_.name -eq $ask.use }
    if (-not $there) { return @{ error = 'not_used' } }
    if ($ask.kind -eq 'task') {
        $at = $ask.use.LastIndexOf('\') + 1
        $task = @{ TaskPath = $ask.use.Substring(0, $at); TaskName = $ask.use.Substring($at) }
        Set-ScheduledTask @task -User $who.full -Password $ask.new | Out-Null
    } elseif ($ask.kind -eq 'app_pool') {
        # IIS starts a pool's processes anew when its identity changes.
        Set-ItemProperty ('IIS:\AppPools\' + $ask.use) -Name processModel.password -Value $ask.new
    } else {
        $service = Get-CimInstance Win32_Service | Where-Object Name -eq $ask.use
        $code = (Invoke-CimMethod -InputObject $service -MethodName Change -Arguments @{ StartPassword = $ask.new }).ReturnValue
        if ($code) { return @{ error = "service_$code"; text = 'Windows refused to change the service' } }
        try {
            if ($ask.restart -and $service.State -eq 'Running') { Restart-Service $ask.use -Force -WarningAction SilentlyContinue }
            elseif ($ask.start) { Start-Service $ask.use -WarningAction SilentlyContinue }
        } catch { return @{ error = 'restart'; text = (Why $_).Message } }
    }
    @{ ok = $true }
}
# Windows Server 2025 lets only some groups in through SSH. PAMX signs in as the account to
# check its new password, so one that cannot must not be changed.
function Test-SshGroups($user) {
    try {
        $allowed = @(Get-Content "$env:ProgramData\ssh\sshd_config" | ForEach-Object {
            if ($_ -match '^\s*Match\s') { $inMatch = $true }
            if (-not $inMatch -and $_ -match '^\s*AllowGroups\s+(.+)$') {
                [regex]::Matches($Matches[1], '"([^"]+)"|(\S+)') | ForEach-Object { $_.Groups[1].Value + $_.Groups[2].Value }
            }
        })
        $groups = @($user.Groups() | ForEach-Object { $_.GetType().InvokeMember('Name', 'GetProperty', $null, $_, $null) })
    } catch { return $true }
    if (-not $allowed.Count) { return $true }
    foreach ($group in $groups) { foreach ($rule in $allowed) { if ($group -like $rule) { return $true } } }
    $false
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
    try { $who = Names-Of $ask.name $ask.domain } catch { Say @{ error = 'no_user' }; exit }
    if ($ask.op -eq 'uses') { Say (Find-Uses $who.names); exit }
    if ($ask.op -eq 'update') { Say (Update-Use $ask $who); exit }
    $user = [ADSI]"WinNT://$env:COMPUTERNAME/$($ask.name),user"
    if (-not $user.Name) { Say @{ error = 'no_user' }; exit }
    $uses = Find-Uses $who.names
    $new = @($uses.found | Where-Object { $ask.allow -notcontains "$($_.kind):$($_.name)" })
    if ($new.Count) { Say @{ error = 'in_use'; uses = $new }; exit }
    if ($null -eq $ask.old -and -not (Test-SshGroups $user)) { Say @{ error = 'no_ssh' }; exit }
    if ($null -ne $ask.old) { $user.ChangePassword($ask.old, $ask.new) } else { $user.SetPassword($ask.new) }
    Say @{ ok = $true; unread = $uses.unread }
} catch {
    $why = Why $_
    Say @{ error = ('{0:x8}' -f $why.HResult); text = $why.Message }
}
