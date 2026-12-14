#requires -Version 5.1
[CmdletBinding()]
param([switch]$Save, [switch]$Check, [switch]$FullHistory)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Common.ps1"

function Get-PortableGitPlan([string]$Repo) {
    # The same read-only checks gate both readiness and real capture.
    # Return paths only to the caller, never as part of the readiness report.
    $stage = 'HOST'
    try {
        $base = Confirm-ArchiveHost
        $target = Join-Path ([IO.Path]::GetDirectoryName($base)) 'SquashGitPortable'
        Assert-ArchivePath $target
        $stage = 'TOKEN'
        if ($env:SEA_TOKEN -or $env:GITHUB_TOKEN -or $env:GH_TOKEN) { throw 'Use a token-free session.' }
        $stage = 'TOOLS'
        $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        $git = (Get-Command git.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        Assert-ArchiveProgram $python 'python.exe'
        Assert-ArchiveProgram $git 'git.exe'
        & $python -I -S -B -c 'import sys; sys.exit(int(sys.version_info < (3, 11)))' 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required.' }
        & $git --version 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Git for Windows required.' }

        $stage = 'CHECKOUT'
        if (!(Test-Path -LiteralPath "$Repo\.git") -or !(Test-Path -LiteralPath "$Repo\archive.py" -PathType Leaf)) {
            throw 'Use the reviewed archive checkout.'
        }
        $changes = & $git --no-optional-locks -C $Repo -c core.fsmonitor=false status --porcelain --untracked-files=all -- '*.py' 'windows' 2>$null
        if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Use a clean checkout.' }
        $commit = & $git --no-optional-locks -C $Repo rev-parse --verify HEAD 2>$null
        if ($LASTEXITCODE -ne 0 -or $commit -isnot [string] -or $commit -cnotmatch '^[0-9a-f]{40}\z') {
            throw 'Cannot identify checkout.'
        }

        $stage = 'SPACE'
        $free = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($target)).AvailableFreeSpace
        if ($free -lt 2GB) { throw 'Reserve at least 2 GiB of free space.' }
        $stage = 'TARGET'
        $exists = Test-Path -LiteralPath $target
        if ($exists) { Assert-ArchiveTree $target }

        return [pscustomobject]@{
            Repo = $Repo; Target = $target; Python = $python; Git = $git
            Commit = $commit; FreeGiB = [math]::Floor($free / 1GB)
            TargetExists = [bool]$exists
        }
    } catch {
        # No local paths, account names, inherited tokens or raw command errors.
        throw "Portable Git preflight blocked: $stage. See windows/PREFLIGHT.md."
    }
}

function Invoke-PortableGitCapture($Plan, [switch]$FullHistory) {
    # The only branch that may create a vault or transfer Git objects.
    if (!(Test-Path -LiteralPath $Plan.Target)) {
        [void][IO.Directory]::CreateDirectory($Plan.Target, (New-ArchiveAcl))
    }
    Assert-ArchiveTree $Plan.Target
    $prior = $env:PATH
    try {
        $env:PATH = [IO.Path]::GetDirectoryName($Plan.Git) + ';' + $env:SystemRoot + '\System32'
        $extra = @()
        if ($FullHistory) { $extra = @('--history-archive', $Plan.Repo) }
        & $Plan.Python -E -s -S -B -X utf8 "$($Plan.Repo)\archive.py" git-only --root $Plan.Target @extra
        if ($LASTEXITCODE -ne 0) { throw 'Incomplete Git capture. Preserve existing files and retry.' }
        Write-Output "Verified private Git archive: $($Plan.Target)"
    } finally { $env:PATH = $prior }
}

function Invoke-PortableGitCommand([string]$Repo, [switch]$Save, [switch]$Check, [switch]$FullHistory) {
    if ($Save -and $Check) { throw 'Choose either -Check or -Save, not both.' }
    if ($FullHistory -and !$Save) { throw '-FullHistory requires explicit -Save.' }
    if (!$Save -and !$Check) {
        Write-Output 'Preview only. Use -Check for readiness or -Save for a local Git archive. No scheduled task or token required.'
        return
    }

    $plan = Get-PortableGitPlan $Repo
    if ($Check) {
        # A readiness result is not proof of capture, completeness or backup.
        [ordered]@{
            ready = $true
            checkout_commit = $plan.Commit
            free_gib = $plan.FreeGiB
            target_exists = $plan.TargetExists
            capture_attempted = $false
        } | ConvertTo-Json -Compress
        return
    }
    Invoke-PortableGitCapture $plan -FullHistory:$FullHistory
}

Invoke-PortableGitCommand -Repo ([IO.Directory]::GetParent($PSScriptRoot).FullName) -Save:$Save -Check:$Check -FullHistory:$FullHistory
