#requires -Version 5.1
[CmdletBinding()]
param([switch]$Activate, [switch]$WithToken, [ValidateRange(0,65536)][int]$MaxMiB = 65536)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (!$Activate) {
    Write-Output 'Preview only. No task, credentials, files or requests. Read windows/README.md before activation.'
    return
}
. "$PSScriptRoot\Common.ps1"
$base = Confirm-ArchiveHost
if ($env:SEA_TOKEN) { throw 'Clear inherited SEA_TOKEN before setup.' }
if (Test-Path -LiteralPath $base) { throw 'Existing installation or vault. Refusing to overwrite.' }

$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$git = (Get-Command git.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
foreach ($program in @($python, $git)) {
    Assert-ArchivePath $program
    Assert-OrdinaryItem ([IO.File]::GetAttributes($program))
    if ($program -match '\\WindowsApps\\') { throw 'Use an installed executable, not an app alias.' }
}
& $python -I -S -B -c 'import sys; sys.exit(int(sys.version_info < (3, 11)))'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required.' }
& $git --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Git for Windows required.' }

$repo = [IO.Directory]::GetParent($PSScriptRoot).FullName
if (!(Test-Path -LiteralPath "$repo\.git") -or !(Test-Path -LiteralPath "$repo\archive.py" -PathType Leaf)) {
    throw 'Install from the reviewed archive checkout.'
}
$changes = & $git --no-optional-locks -C $repo -c core.fsmonitor=false status --porcelain -- '*.py' 'windows'
if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Use a clean checkout.' }
$modules = @(& $git -C $repo ls-files -- ':(top,glob)*.py')
if ($LASTEXITCODE -ne 0 -or 'archive.py' -notin $modules) { throw 'Missing tracked archive modules.' }
$version = & $git -C $repo rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot identify checkout.' }
$files = @($modules) + @('windows/Common.ps1', 'windows/Run.ps1')
$name = 'SquashArchiveV1-' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$schedule = New-ArchiveSchedule $base

# Only a new, empty private directory receives files. No task replacement.
[void][IO.Directory]::CreateDirectory($base, (New-ArchiveAcl))
Assert-ArchiveTree $base
foreach ($dir in @('app','tmp','vault')) {
    [void][IO.Directory]::CreateDirectory("$base\$dir", (New-ArchiveAcl))
}
$hashes = @{}
foreach ($relative in $files) {
    if ($relative -notmatch '^(windows/(Run|Common)\.ps1|[A-Za-z0-9_]+\.py)$') { throw 'Unexpected runtime path.' }
    $source = Join-Path $repo $relative
    Assert-OrdinaryItem ([IO.File]::GetAttributes($source))
    $leaf = [IO.Path]::GetFileName($relative)
    [IO.File]::Copy($source, "$base\app\$leaf", $false)
    $hashes[$leaf] = (Get-FileHash -LiteralPath "$base\app\$leaf" -Algorithm SHA256).Hash
}
$config = @{
    commit = $version
    files = $hashes
    python = $python
    git = $git
    authenticated = [bool]$WithToken
    maxMiB = $MaxMiB
}
[IO.File]::WriteAllText("$base\config.json", ($config | ConvertTo-Json -Depth 4))

if ($WithToken) {
    $credential = Read-Host -AsSecureString 'Fine-grained GitHub token, read-only on the source only'
    try {
        if (!$credential.Length) { throw 'Empty credential.' }
        $cipher = ConvertFrom-SecureString -SecureString $credential
        [IO.File]::WriteAllText("$base\credential.dpapi", $cipher)
    } finally { $credential.Dispose() }
}
Assert-ArchiveTree $base
Register-ScheduledTask -TaskName $name -InputObject $schedule -ErrorAction Stop | Out-Null
Write-Output "Registered $name. First run is scheduled in five minutes."
