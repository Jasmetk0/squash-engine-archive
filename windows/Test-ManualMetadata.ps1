#requires -Version 5.1
# Synthetic only. No source requests, private originals, real token or scheduler.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$preview = . "$PSScriptRoot\Manual-Metadata.ps1"
if ($preview -notlike 'Preview only.*') { throw 'Missing safe preview.' }
function Assert-Rejected([scriptblock]$Action) {
    try { & $Action } catch { return }
    throw 'Unsafe mode accepted.'
}
Assert-Rejected { Get-ManualMode $true $true $false }
Assert-Rejected { Get-ManualMode $false $true $true }
Assert-Rejected { Get-ManualMode $false $false $true }
if ((Get-ManualMode $true $false $true) -ne 'sync' -or
    (Get-ManualMode $false $true $false) -ne 'verify') { throw 'Wrong operation.' }
$base = 'C:\Users\Local User\AppData\Local\SquashArchiveManualV1'
$code = 'C:\Archive Code'
$python = 'C:\Python\python.exe'
$git = 'C:\Git\git.exe'
foreach ($auth in @($false,$true)) {
    $plan = New-ManualProcess $base $python $git $code sync $auth
    $requests = if ($auth) { 750 } else { 45 }
    if ($plan.Arguments -ne ('-E -s -S -B -X utf8 archive.py sync --root "' + $base + '\vault" --requests ' + $requests + ' --max-mib 0') -or
        $plan.WorkingDirectory -ne $code -or $plan.UseShellExecute -or
        !$plan.RedirectStandardError -or !$plan.RedirectStandardOutput -or
        $plan.EnvironmentVariables.ContainsKey('SEA_TOKEN') -or
        $plan.EnvironmentVariables.ContainsKey('GITHUB_TOKEN') -or
        $plan.EnvironmentVariables['TEMP'] -ne "$base\tmp") { throw 'Unsafe sync command.' }
}
$check = New-ManualProcess $base $python $git $code verify $false
if ($check.Arguments -notlike '*archive.py verify --root *' -or $check.Arguments -match 'sync|--max-mib|--requests') {
    throw 'Verify is not independent.'
}
Assert-Rejected { New-ManualProcess $base $python $git $code verify $true }
$safe = ConvertTo-ManualCounts '{"requests":3,"paused":true,"metadata":{"records":4,"bytes":11,"body":"synthetic private"},"git":{"commits":2,"missing":0},"failures":["private detail"],"backlog":-1,"extra":"private"}'
if ($safe.Count -ne 7 -or $safe['requests'] -ne 3 -or !$safe['paused'] -or $safe['metadata_records'] -ne 4 -or
    $safe['metadata_bytes'] -ne 11 -or $safe['git_commits'] -ne 2 -or $safe['git_missing'] -ne 0 -or
    $safe['failure_count'] -ne 1 -or ($safe | ConvertTo-Json -Compress) -match 'private|backlog|extra') {
    throw 'Report was not filtered.'
}
if ((ConvertTo-ManualCounts 'invalid').Count) { throw 'Invalid report accepted.' }

# Real child process with generated synthetic secret; never prints the secret.
$cmd = "$env:SystemRoot\System32\cmd.exe"
$child = New-ManualProcess $base $cmd $git ([Environment]::SystemDirectory) sync $true
$child.Arguments = '/d /c if defined SEA_TOKEN echo {"requests":1}'
$secret = ConvertTo-SecureString -String ([guid]::NewGuid().ToString('N')) -AsPlainText -Force
try {
    $actual = Invoke-ManualChild $child $secret
    if ($actual.ExitCode -ne 0 -or $actual.Counts['requests'] -ne 1 -or
        $child.EnvironmentVariables.ContainsKey('SEA_TOKEN')) { throw 'Ephemeral handoff failed.' }
    $child.Arguments = '/d /c if not defined SEA_TOKEN echo {"requests":0}'
    $actual = Invoke-ManualChild $child $null
    if ($actual.ExitCode -ne 0 -or $actual.Counts['requests'] -ne 0) { throw 'Token escaped into verification.' }
} finally { $secret.Dispose() }

# Stub the child only after exercising actual process isolation. A failed
# sync must still verify, and integrity cannot imply completeness.
$script:calls = 0
function Invoke-ManualChild($Info, $Secret) {
    $script:calls++
    if ($script:calls -eq 1) { return [pscustomobject]@{ExitCode=1; Counts=[ordered]@{paused=$true}} }
    if ($null -ne $Secret) { throw 'Verify received credentials.' }
    return [pscustomobject]@{ExitCode=0; Counts=[ordered]@{metadata_records=1;git_commits=1}}
}
$receipt = Invoke-ManualCycle $child $check $null
if ($script:calls -ne 2 -or $receipt['sync_exit'] -ne 1 -or !$receipt['integrity_verified'] -or
    $receipt['completeness_claimed']) { throw 'Failed sync was not kept separate from integrity.' }
Write-Output 'PASS Windows manual metadata mode, zero binary budget, ephemeral credential and independent verification.'
