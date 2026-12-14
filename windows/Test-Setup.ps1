#requires -Version 5.1
# Offline. Never registers a task or invokes archive.py.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Desktop') { throw 'Use Windows PowerShell 5.1.' }
foreach ($script in Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.ps1') {
    $tokens = $null
    $errors = $null
    [void][Management.Automation.Language.Parser]::ParseFile($script.FullName, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw $errors[0] }
}
. "$PSScriptRoot\Common.ps1"
function Assert-Rejected([scriptblock]$Action) {
    try { & $Action } catch { return }
    throw 'Unsafe input accepted.'
}

$preview = & "$PSScriptRoot\Install.ps1" -WithToken
if ($preview -notlike 'Preview only.*') { throw 'Missing opt-in gate.' }
Assert-Rejected { & "$PSScriptRoot\Run.ps1" }
$sample = 'C:\Users\Local User\AppData\Local\SquashArchiveV1'
Assert-ArchivePath $sample
foreach ($bad in @('\\server\share','C:\Users\Public\vault','C:\OneDrive - Work\vault','C:\folder\..\vault',
        'C:\safe\file:stream','C:\.git\vault','C:\tmp\"unsafe','C:relative','D:\')) {
    Assert-Rejected { Assert-ArchivePath $bad }
}
Assert-ArchiveVolume 'Fixed' 'NTFS' 1
foreach ($badStatus in @($null,0,2,3,4,5,6,7,8)) {
    Assert-Rejected { Assert-ArchiveVolume 'Fixed' 'NTFS' $badStatus }
}
Assert-Rejected { Assert-ArchiveVolume 'Network' 'NTFS' 1 }
Assert-Rejected { Assert-ArchiveVolume 'Fixed' 'exFAT' 1 }
Assert-Rejected { Assert-OrdinaryItem ([IO.FileAttributes]::ReparsePoint) }
Assert-ArchiveAcl (New-ArchiveAcl)
$badAcl = New-ArchiveAcl
$badAcl.SetAccessRuleProtection($false, $false)
Assert-Rejected { Assert-ArchiveAcl $badAcl }

$owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
$fileAcl = [Security.AccessControl.FileSecurity]::new()
$fileAcl.SetOwner($owner)
$fileAcl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($owner, 'FullControl', 'Allow'))
Assert-ArchiveFileRules $fileAcl
$broader = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
$fileAcl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($broader, 'Read', 'Allow'))
Assert-Rejected { Assert-ArchiveFileRules $fileAcl }
Assert-Rejected { Assert-ArchiveProgram 'C:\Git;untrusted\git.exe' 'git.exe' }
Assert-Rejected { Assert-ArchiveProgram 'C:\Python\cmd.exe' 'python.exe' }
$sync = New-ArchiveProcess $sample 'C:\Python\python.exe' 'C:\Git\git.exe' sync $true
$anon = New-ArchiveProcess $sample 'C:\Python\python.exe' 'C:\Git\git.exe' sync $false
$verify = New-ArchiveProcess $sample 'C:\Python\python.exe' 'C:\Git\git.exe' verify $false
if ($sync.Arguments -notlike '*sync --root "*\vault" --requests 750 --max-mib 65536' -or
    $anon.Arguments -notlike '*--requests 45 --max-mib 65536' -or $verify.Arguments -notlike '*verify --root "*\vault"' -or
    $sync.UseShellExecute -or !$sync.RedirectStandardOutput -or !$sync.RedirectStandardError -or
    $sync.EnvironmentVariables.ContainsKey('SEA_TOKEN') -or $sync.EnvironmentVariables.ContainsKey('GITHUB_TOKEN')) {
    throw 'Unsafe collector command or environment.'
}
$custom = New-ArchiveProcess $sample 'C:\Python\python.exe' 'C:\Git\git.exe' sync $true 3072
if ($custom.Arguments -notlike '*--max-mib 3072') { throw 'Incorrect byte budget.' }
Assert-Rejected { New-ArchiveProcess $sample 'C:\Python\python.exe' 'C:\Git\git.exe' sync $true -1 }
# Build CIM objects only. No registration or task execution.
$task = New-ArchiveSchedule $sample
if (@($task.Triggers).Count -ne 2 -or !$task.Settings.StartWhenAvailable -or
    $task.Actions[0].Arguments -notlike '*Run.ps1" -Scheduled' -or
    $task.Actions[0].Arguments -match 'SEA_TOKEN|credential') {
    throw 'Unexpected task definition.'
}
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('sea-test-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($tmp, (New-ArchiveAcl))
try {
    Assert-ArchiveTree $tmp
    [void][IO.Directory]::CreateDirectory("$tmp\.git")
    Assert-Rejected { Assert-ArchiveAncestors $tmp }
    $fake = ConvertTo-SecureString -String ([guid]::NewGuid().ToString('N')) -AsPlainText -Force
    try { [IO.File]::WriteAllText("$tmp\fake.dpapi", (ConvertFrom-SecureString $fake)) }
    finally { $fake.Dispose() }
    # Exercise process isolation using a random synthetic value and only the local command interpreter.
    $mock = New-ArchiveProcess $sample "$env:SystemRoot\System32\cmd.exe" 'C:\Git\git.exe' sync $true
    $mock.WorkingDirectory = $tmp
    $mock.Arguments = '/d /c if not defined SEA_TOKEN exit /b 9'
    $code = Invoke-ArchiveProcess $mock "$tmp\fake.dpapi"
    if ($code -ne 0 -or $mock.EnvironmentVariables.ContainsKey('SEA_TOKEN')) { throw 'DPAPI handoff failed.' }
} finally { [IO.Directory]::Delete($tmp, $true) }
Write-Output 'PASS Windows offline setup checks (no activation, no archive sync).'

$preview = & "$PSScriptRoot\Save-Git.ps1"
if ($preview -notlike 'Preview only.*') { throw 'Expected a non-activating preview.' }
