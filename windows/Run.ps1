#requires -Version 5.1
[CmdletBinding()]
param([switch]$Scheduled)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (!$Scheduled) { throw 'Only the activated task can run the local snapshot.' }
. "$PSScriptRoot\Common.ps1"
$base = Confirm-ArchiveHost
if ($PSScriptRoot -ne "$base\app" -or $env:SEA_TOKEN) { throw 'Invalid runtime location or inherited token.' }
Assert-ArchiveTree $base
foreach ($dir in @('app','tmp','vault')) {
    Assert-ArchiveAcl ([IO.Directory]::GetAccessControl("$base\$dir"))
}
$lock = [IO.File]::Open("$base\run.lock", 'OpenOrCreate', 'ReadWrite', 'None')
try {
    Assert-ArchivePrivateFile "$base\config.json"
    $config = [IO.File]::ReadAllText("$base\config.json") | ConvertFrom-Json
    Assert-ArchiveProgram $config.python 'python.exe'
    Assert-ArchiveProgram $config.git 'git.exe'
    $expected = @($config.files.PSObject.Properties)
    $actual = @([IO.Directory]::GetFileSystemEntries("$base\app"))
    if ($actual.Count -ne $expected.Count) { throw 'Changed runtime.' }
    foreach ($entry in $expected) {
        $leaf = $entry.Name
        if ($leaf -notmatch '^[A-Za-z0-9_]+\.(ps1|py)$') { throw 'Invalid runtime file.' }
        Assert-ArchivePrivateFile "$base\app\$leaf"
        if ((Get-FileHash -LiteralPath "$base\app\$leaf" -Algorithm SHA256).Hash -ne $entry.Value) {
            throw 'Runtime integrity check failed.'
        }
    }
    $credential = if ($config.authenticated) { "$base\credential.dpapi" } else { '' }
    if ($credential) { Assert-ArchivePrivateFile $credential }
    $sync = New-ArchiveProcess $base $config.python $config.git 'sync' $config.authenticated $config.maxMiB
    $syncCode = Invoke-ArchiveProcess $sync $credential
    $verify = New-ArchiveProcess $base $config.python $config.git 'verify' $false
    $verifyCode = Invoke-ArchiveProcess $verify ''
    $status = @{
        at = [DateTime]::UtcNow.ToString('o')
        sync = $syncCode
        verify = $verifyCode
        commit = $config.commit
    }
    [IO.File]::WriteAllText("$base\last-run.json", ($status | ConvertTo-Json))
    if ($verifyCode -ne 0) { exit 3 }
    if ($syncCode -ne 0) { exit 2 }
} finally { $lock.Dispose() }
