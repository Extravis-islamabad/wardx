# Fetch passwords and keys from PAMX at run time.
#
#   Connect-Pamx -Url https://pamx.example.com -Credential (Get-Credential)   # client ID and secret
#   $login = Get-PamxCredential db-01 -UserName app
#   Invoke-Command -ComputerName $login.Address -Credential $login.Credential { hostname }
#
# Certificates are checked against the Windows certificate store: put a private CA there.

Set-StrictMode -Version 2.0
$script:Session = $null

function Get-PamxField($Object, [string]$Name) {
    if ($null -ne $Object -and $Object.PSObject.Properties[$Name]) { return $Object.$Name }
    return $null
}

function Invoke-PamxCall([string]$Path, [hashtable]$Body, [string]$Token) {
    $headers = @{ Accept = 'application/json' }
    if ($Token) { $headers.Authorization = "Bearer $Token" }
    $call = @{
        Uri                = $script:Session.Base + $Path
        Method             = 'Post'
        Headers            = $headers
        ContentType        = 'application/json; charset=utf-8'
        Body               = [Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 5))
        TimeoutSec         = 15
        # A redirect would take the token or the client secret to another server.
        MaximumRedirection = 0
        UseBasicParsing    = $true
        ErrorAction        = 'Stop'
    }
    $oldProtocol = [Net.ServicePointManager]::SecurityProtocol
    try {
        if ($PSVersionTable.PSVersion.Major -lt 6) {
            [Net.ServicePointManager]::SecurityProtocol = $oldProtocol -bor [Net.SecurityProtocolType]::Tls12
        }
        $answer = Invoke-RestMethod @call
    }
    catch {
        $text = $null
        if ($_.ErrorDetails) { $text = $_.ErrorDetails.Message }
        $refusal = $null
        if ($text) { try { $refusal = Get-PamxField ($text | ConvertFrom-Json) 'error' } catch { $refusal = $null } }
        if ($refusal) {
            $exception = New-Object InvalidOperationException ('PAMX: {0} ({1})' -f $refusal.message, $refusal.code)
            $exception.Data['PamxCode'] = [string]$refusal.code
            throw $exception
        }
        throw (New-Object InvalidOperationException ('PAMX cannot be reached: ' + $_.Exception.Message))
    }
    finally {
        [Net.ServicePointManager]::SecurityProtocol = $oldProtocol
    }
    $data = Get-PamxField $answer 'data'
    if ($null -eq $data) { throw (New-Object InvalidOperationException 'This address does not answer like PAMX') }
    return $data
}

function Get-PamxToken {
    $s = $script:Session
    if ($null -eq $s) { throw (New-Object InvalidOperationException 'Run Connect-Pamx first') }
    if ($s.Token -and [DateTime]::UtcNow -lt $s.TokenEnds) { return $s.Token }
    $login = $s.Login.GetNetworkCredential()
    $asked = [DateTime]::UtcNow
    $data = Invoke-PamxCall '/token' @{ client_id = $s.Login.UserName; client_secret = $login.Password }
    $s.Token = $data.access_token
    $s.TokenEnds = $asked.AddSeconds([Math]::Max($data.expires_in - 20, $data.expires_in / 2))
    return $s.Token
}

<#
.SYNOPSIS
Signs an application in to PAMX for this PowerShell session.
.PARAMETER Credential
The client ID as user name and the client secret as password. Without it, the environment
variables PAMX_CLIENT_ID and PAMX_CLIENT_SECRET are used.
.EXAMPLE
Connect-Pamx -Url https://pamx.example.com -Credential (Import-Clixml C:\ProgramData\app\pamx.xml)
#>
function Connect-Pamx {
    [CmdletBinding()]
    param(
        [string]$Url = $env:PAMX_URL,
        [Management.Automation.PSCredential]$Credential
    )
    $address = $null
    if (-not [Uri]::TryCreate($Url, [UriKind]::Absolute, [ref]$address) -or
        ($address.Scheme -ne 'https' -and -not ($address.Scheme -eq 'http' -and $address.IsLoopback))) {
        throw (New-Object ArgumentException 'The address of PAMX has to start with https://')
    }
    if (-not $Credential) {
        if (-not $env:PAMX_CLIENT_ID -or -not $env:PAMX_CLIENT_SECRET) {
            throw (New-Object ArgumentException 'Give -Credential, or set PAMX_CLIENT_ID and PAMX_CLIENT_SECRET')
        }
        $secret = New-Object Security.SecureString
        foreach ($char in $env:PAMX_CLIENT_SECRET.ToCharArray()) { $secret.AppendChar($char) }
        $Credential = New-Object Management.Automation.PSCredential $env:PAMX_CLIENT_ID, $secret
    }
    $before = $script:Session
    $script:Session = @{
        Base      = $address.AbsoluteUri.TrimEnd('/') + '/api/v1/provider'
        Login     = $Credential
        Token     = $null
        TokenEnds = [DateTime]::MinValue
        Kept      = @{}
    }
    try { $null = Get-PamxToken } catch { $script:Session = $before; throw }
}

<#
.SYNOPSIS
Forgets the sign-in and every credential kept in memory.
#>
function Disconnect-Pamx {
    [CmdletBinding()]
    param()
    $script:Session = $null
}

<#
.SYNOPSIS
Fetches the credential of an account from PAMX.
.DESCRIPTION
Returns its Target, Address, UserName, Credential (for -Credential parameters; only when it is a
password), Secret (every part of it) and VersionId. It is kept in memory for as long as its folder
in PAMX allows.
.PARAMETER Fresh
Leaves out what is kept in memory. Use it once when the system behind it refuses the login:
PAMX may just have changed the password.
.EXAMPLE
(Get-PamxCredential db-01 -UserName app).Credential
#>
function Get-PamxCredential {
    [CmdletBinding(DefaultParameterSetName = 'Name')]
    param(
        [Parameter(Mandatory, Position = 0, ParameterSetName = 'Name')][string]$Target,
        [Parameter(Mandatory, ParameterSetName = 'Address')][string]$Address,
        [Parameter(Mandatory, ParameterSetName = 'ExternalRef')][string]$ExternalRef,
        [Parameter(Mandatory, ParameterSetName = 'Id')][Guid]$AccountId,
        [Parameter(ParameterSetName = 'Name')]
        [Parameter(ParameterSetName = 'Address')]
        [Parameter(ParameterSetName = 'ExternalRef')]
        [string]$UserName,
        [Parameter(ParameterSetName = 'Name')]
        [Parameter(ParameterSetName = 'Address')]
        [Parameter(ParameterSetName = 'ExternalRef')]
        [ValidateSet('ssh', 'api', 'enable', 'snmp')][string]$Kind = 'ssh',
        [switch]$Fresh
    )
    $body = @{ purpose = 'other' }
    $path = '/credentials/fetch'
    switch ($PSCmdlet.ParameterSetName) {
        'Name' { $body.target = @{ name = $Target } }
        'Address' { $body.target = @{ address = $Address } }
        'ExternalRef' { $body.target = @{ external_ref = $ExternalRef } }
        'Id' { $path = "/credentials/$AccountId/fetch" }
    }
    if ($PSCmdlet.ParameterSetName -ne 'Id') {
        $body.kind = $Kind
        if ($UserName) { $body.username = $UserName }
    }
    $token = Get-PamxToken
    $s = $script:Session
    $key = '{0}|{1}|{2}|{3}|{4}|{5}|{6}' -f $PSCmdlet.ParameterSetName, $Target, $Address, $ExternalRef, $AccountId, $UserName, $Kind
    if (-not $Fresh -and $s.Kept.ContainsKey($key) -and $s.Kept[$key].Ends -gt [DateTime]::UtcNow) {
        return $s.Kept[$key].Found
    }
    $asked = [DateTime]::UtcNow
    try { $data = Invoke-PamxCall $path $body $token }
    catch {
        if ($_.Exception.Data['PamxCode'] -ne 'invalid_token') { throw }
        $s.Token = $null
        $data = Invoke-PamxCall $path $body (Get-PamxToken)
    }
    $credential = $null
    $password = Get-PamxField $data.secret 'password'
    if ($password) {
        $secure = New-Object Security.SecureString
        foreach ($char in $password.ToCharArray()) { $secure.AppendChar($char) }
        $credential = New-Object Management.Automation.PSCredential $data.username, $secure
    }
    $found = [pscustomobject]@{
        PSTypeName = 'Pamx.Credential'
        Target     = $data.target.name
        Address    = $data.target.address
        UserName   = $data.username
        Kind       = $data.kind
        AccountId  = $data.account_id
        VersionId  = $data.version_id
        Credential = $credential
        Secret     = $data.secret
    }
    # Shown on a screen or in a transcript, it leaves out the secret itself.
    $shown = New-Object Management.Automation.PSPropertySet 'DefaultDisplayPropertySet',
        ([string[]]('Target', 'Address', 'UserName', 'Kind', 'Credential'))
    $found | Add-Member MemberSet PSStandardMembers ([Management.Automation.PSMemberInfo[]]@($shown))
    if ($data.max_cache_seconds -gt 0) {
        $s.Kept[$key] = @{ Found = $found; Ends = $asked.AddSeconds($data.max_cache_seconds) }
    }
    else { $s.Kept.Remove($key) }
    return $found
}

Export-ModuleMember -Function Connect-Pamx, Disconnect-Pamx, Get-PamxCredential
