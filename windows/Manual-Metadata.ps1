#requires -Version 5.1
[CmdletBinding()]
param([switch]$Collect, [switch]$Verify, [switch]$WithToken)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Common.ps1"

function Get-ManualMode([bool]$Collect, [bool]$Verify, [bool]$WithToken) {
    if (($Collect -and $Verify) -or ($WithToken -and !$Collect)) {
        throw 'Choose -Collect or -Verify. -WithToken requires -Collect.'
    }
    if ($Collect) { return 'sync' }
    if ($Verify) { return 'verify' }
    return 'preview'
}

function Get-ManualBase([string]$Installation) {
    Assert-ArchivePath $Installation
    $base = Join-Path ([IO.Path]::GetDirectoryName($Installation)) 'SquashArchiveManualV1'
    Assert-ArchivePath $base
    foreach ($cloud in @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer)) {
        if ($cloud -and ($base + '\').StartsWith($cloud.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Cloud sync is forbidden.'
        }
    }
    return $base
}

function New-ManualProcess([string]$Base, [string]$Python, [string]$Git, [string]$Code,
        [ValidateSet('sync','verify')]$Operation, [bool]$Authenticated) {
    Assert-ArchivePath $Code
    if ($Operation -eq 'verify' -and $Authenticated) { throw 'Verification must be token-free.' }
    # Reuse the reviewed process/environment boundary. The fixed zero is
    # not a user-adjustable budget; this command never fetches binary logs/ZIPs.
    $info = New-ArchiveProcess $Base $Python $Git $Operation $Authenticated 0
    $info.WorkingDirectory = $Code
    return $info
}

function ConvertTo-ManualCounts([string]$Report) {
    $out = [ordered]@{}
    if (!$Report -or $Report.Length -gt 262144) { return $out }
    try { $parsed = ConvertFrom-Json -InputObject $Report -ErrorAction Stop }
    catch { return $out }
    if ($parsed -isnot [pscustomobject]) { return $out }
    $groups = [ordered]@{
        root = @('requests','response_bytes','gaps','backlog','partial')
        metadata = @('records','versions','pages','bytes')
        git = @('commits','objects','refs','bundle_bytes','missing','baseline_ids')
        pagination = @('tracked','finished','drift','total_changed')
    }
    foreach ($group in $groups.Keys) {
        $node = $parsed
        if ($group -ne 'root') {
            $prop = $parsed.PSObject.Properties[$group]
            if ($null -eq $prop -or $prop.Value -isnot [pscustomobject]) { continue }
            $node = $prop.Value
        }
        foreach ($name in $groups[$group]) {
            $field = $node.PSObject.Properties[$name]
            if ($null -ne $field -and ($field.Value -is [int] -or $field.Value -is [long]) -and $field.Value -ge 0) {
                $key = if ($group -eq 'root') { $name } else { $group + '_' + $name }
                $out[$key] = $field.Value
            }
        }
    }
    $paused = $parsed.PSObject.Properties['paused']
    if ($null -ne $paused -and $paused.Value -is [bool]) { $out['paused'] = $paused.Value }
    $failures = $parsed.PSObject.Properties['failures']
    if ($null -ne $failures -and $failures.Value -is [array]) { $out['failure_count'] = $failures.Value.Count }
    return $out
}

function Invoke-ManualChild([Diagnostics.ProcessStartInfo]$Info, [Security.SecureString]$Secret) {
    if ($Info.EnvironmentVariables.ContainsKey('SEA_TOKEN')) { throw 'Unexpected inherited token.' }
    $process = [Diagnostics.Process]::new()
    try {
        $process.StartInfo = $Info
        try {
            if ($null -ne $Secret) {
                if (!$Secret.Length) { throw 'Empty token.' }
                $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secret)
                try { $Info.EnvironmentVariables['SEA_TOKEN'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
                finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
            }
            if (!$process.Start()) { throw 'Collector launch failed.' }
        } finally { $Info.EnvironmentVariables.Remove('SEA_TOKEN') }
        $errDrain = $process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $report = $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        $errDrain.Wait()
        return [pscustomobject]@{ ExitCode = $process.ExitCode; Counts = (ConvertTo-ManualCounts $report) }
    } finally { $process.Dispose() }
}

function Invoke-ManualCycle([Diagnostics.ProcessStartInfo]$Sync, [Diagnostics.ProcessStartInfo]$Check,
        [Security.SecureString]$Secret) {
    $syncResult = $null
    if ($null -ne $Sync) { $syncResult = Invoke-ManualChild $Sync $Secret }
    # Verify even when sync returned an error: durable partial progress can
    # still be intact. Verification is separate from historical completeness.
    $verified = Invoke-ManualChild $Check $null
    $receipt = [ordered]@{
        verify_exit = $verified.ExitCode
        integrity_verified = ($verified.ExitCode -eq 0 -and $verified.Counts.Contains('metadata_records') -and $verified.Counts.Contains('git_commits'))
        verify_counts = $verified.Counts
        completeness_claimed = $false
    }
    if ($null -ne $syncResult) {
        $receipt['sync_exit'] = $syncResult.ExitCode
        $receipt['sync_counts'] = $syncResult.Counts
    }
    return $receipt
}

function Invoke-ManualCommand([string]$Repo, [bool]$Collect, [bool]$Verify, [bool]$WithToken) {
    $mode = Get-ManualMode $Collect $Verify $WithToken
    if ($mode -eq 'preview') {
        Write-Output 'Preview only. No download, files, credentials or scheduler. Read windows/MANUAL_METADATA.md.'
        return
    }

    $base = Get-ManualBase (Confirm-ArchiveHost)
    if ($env:SEA_TOKEN -or $env:GITHUB_TOKEN -or $env:GH_TOKEN) { throw 'Use a token-free parent session.' }
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $git = (Get-Command git.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    Assert-ArchiveProgram $python 'python.exe'
    Assert-ArchiveProgram $git 'git.exe'
    & $python -I -S -B -c 'import sys; sys.exit(int(sys.version_info < (3, 11)))' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required.' }
    if (!(Test-Path -LiteralPath "$Repo\.git") -or !(Test-Path -LiteralPath "$Repo\archive.py" -PathType Leaf)) {
        throw 'Use a reviewed archive checkout.'
    }
    $changes = & $git --no-optional-locks -C $Repo -c core.fsmonitor=false status --porcelain --untracked-files=all -- '*.py' 'windows' 2>$null
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Use a clean checkout.' }
    $commit = & $git --no-optional-locks -C $Repo rev-parse --verify HEAD 2>$null
    if ($LASTEXITCODE -ne 0 -or $commit -isnot [string] -or $commit -cnotmatch '^[0-9a-f]{40}\z') {
        throw 'Cannot identify checkout.'
    }
    if ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($base)).AvailableFreeSpace -lt 2GB) {
        throw 'Reserve space for capture and verification (minimum 2 GiB).'
    }
    $new = !(Test-Path -LiteralPath $base)
    if ($new -and !$Collect) { throw 'No existing manual archive to verify.' }
    # A token is only requested after explicit -Collect -WithToken; no token
    # file, scheduler, persistent environment variable or raw output.
    $secret = $null
    try {
        if ($WithToken) {
            $secret = Read-Host -AsSecureString 'Fine-grained GitHub token, source only, read-only'
            if (!$secret.Length) { throw 'Empty token.' }
        }
        if ($new) {
            [void][IO.Directory]::CreateDirectory($base, (New-ArchiveAcl))
        }
        Assert-ArchiveTree $base
        $lockPath = Join-Path $base 'manual.lock'
        if (Test-Path -LiteralPath $lockPath) { Assert-ArchivePrivateFile $lockPath }
        $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
        try {
            foreach ($dir in @('vault','tmp')) {
                $p = Join-Path $base $dir
                if ($new -and !(Test-Path -LiteralPath $p)) {
                    [void][IO.Directory]::CreateDirectory($p, (New-ArchiveAcl))
                }
                # Never silently initialize a missing component on resume.
                Assert-ArchiveTree $p
            }
            if (Test-Path -LiteralPath "$base\vault\rescue") {
                throw 'Unexpected binary store. Do not mix archive modes.'
            }
            $sync = if ($Collect) { New-ManualProcess $base $python $git $Repo sync $WithToken } else { $null }
            $check = New-ManualProcess $base $python $git $Repo verify $false
            $result = Invoke-ManualCycle $sync $check $secret
            $result['checkout_commit'] = $commit
            $result | ConvertTo-Json -Compress -Depth 4
            if (!$result['integrity_verified'] -or ($Collect -and $result['sync_exit'] -ne 0)) {
                throw 'Capture or verification incomplete. Keep the existing private files.'
            }
        } finally { $lock.Dispose() }
    } finally { if ($null -ne $secret) { $secret.Dispose() } }
}

Invoke-ManualCommand ([IO.Directory]::GetParent($PSScriptRoot).FullName) $Collect $Verify $WithToken
