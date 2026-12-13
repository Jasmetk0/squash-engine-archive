#requires -Version 5.1
# Offline synthetic checks. Does not launch Python, request a credential or create a vault.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$preview = . "$PSScriptRoot\Urgent.ps1" -WithToken
if ($preview -notlike 'Nahled.*') { throw 'Preview missing.' }
$blocked = $false
try { & "$PSScriptRoot\Urgent.ps1" -Download } catch { $blocked = $true }
if (!$blocked) { throw 'Missing token opt-in.' }
$sample = 'C:\Users\Local User\AppData\Local\SquashArchiveV1'
$destination = Get-RescuePath $sample
if ($destination -notlike 'C:\Users\Local User\AppData\Local\SquashRescue-*' -or
    $destination -eq (Get-RescuePath $sample)) { throw 'Destination is not independent.' }
$cmd = "$env:SystemRoot\System32\cmd.exe"
$mock = New-RescueProcess $destination $cmd ([Environment]::SystemDirectory)
if ($mock.UseShellExecute -or !$mock.RedirectStandardError -or !$mock.RedirectStandardOutput -or
    $mock.Arguments -ne ('-E -s -S -B -X utf8 urgent.py --root "' + $destination + '\vault" --hours 24 --max-mib 5120') -or
    $mock.EnvironmentVariables.ContainsKey('SEA_TOKEN') -or $mock.EnvironmentVariables.ContainsKey('GITHUB_TOKEN') -or
    $mock.EnvironmentVariables['TEMP'] -ne "$destination\tmp") { throw 'Unsafe process definition.' }
$blocked = $false
try { New-RescueProcess 'C:\Users\Public\unsafe' $cmd ([Environment]::SystemDirectory) } catch { $blocked = $true }
if (!$blocked) { throw 'Public path accepted.' }
$safe = ConvertTo-RescueCounts '{"eligible":18,"saved":3,"requests":"unexpected","pages":-1,"extra":"private"}'
if ($safe.Count -ne 2 -or $safe['eligible'] -ne 18 -or $safe['saved'] -ne 3) { throw 'Report was not filtered.' }
if ((ConvertTo-RescueCounts 'invalid').Count) { throw 'Invalid report accepted.' }
$secret = ConvertTo-SecureString -String ([guid]::NewGuid().ToString('N')) -AsPlainText -Force
try {
    $mock.Arguments = '/d /c if defined SEA_TOKEN echo {"saved":1}'
    $result = Invoke-RescueChild $mock $secret
    if ($result.ExitCode -ne 0 -or $result.Counts['saved'] -ne 1 -or $mock.EnvironmentVariables.ContainsKey('SEA_TOKEN')) {
        throw 'Ephemeral handoff failed.'
    }
} finally { $secret.Dispose() }
Write-Output 'PASS Windows emergency rescue offline checks.'
