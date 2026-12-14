#requires -Version 5.1
[CmdletBinding()]
param([switch]$Save)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (!$Save) {
    Write-Output 'Preview only. Use -Save for a local Git archive. No scheduled task or token required.'
    return
}
. "$PSScriptRoot\Common.ps1"
$base = Confirm-ArchiveHost
$target = Join-Path ([IO.Path]::GetDirectoryName($base)) 'SquashGitPortable'
Assert-ArchivePath $target
if ($env:SEA_TOKEN -or $env:GITHUB_TOKEN -or $env:GH_TOKEN) { throw 'Use a token-free session.' }
$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$git = (Get-Command git.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
Assert-ArchiveProgram $python 'python.exe'
Assert-ArchiveProgram $git 'git.exe'
$repo = [IO.Directory]::GetParent($PSScriptRoot).FullName
if (!(Test-Path -LiteralPath "$repo\.git") -or !(Test-Path -LiteralPath "$repo\archive.py" -PathType Leaf)) {
    throw 'Install from the reviewed archive checkout.'
}
$changes = & $git --no-optional-locks -C $repo -c core.fsmonitor=false status --porcelain -- '*.py' 'windows'
if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Use a clean checkout.' }
if ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($target)).AvailableFreeSpace -lt 2GB) {
    throw 'Reserve at least 2 GiB of free space.'
}
if (!(Test-Path -LiteralPath $target)) {
    [void][IO.Directory]::CreateDirectory($target, (New-ArchiveAcl))
}
Assert-ArchiveTree $target
$prior = $env:PATH
try {
    $env:PATH = [IO.Path]::GetDirectoryName($git) + ';' + $env:SystemRoot + '\System32'
    & $python -E -s -S -B -X utf8 "$repo\archive.py" git-only --root $target
    if ($LASTEXITCODE -ne 0) { throw 'Incomplete Git capture. Preserve existing files and retry.' }
    Write-Output "Verified private Git archive: $target"
} finally { $env:PATH = $prior }
