#requires -Version 5.1
[CmdletBinding()]
param([switch]$Download, [switch]$WithToken, [string]$ResumeId = '',
      [ValidateRange(1,2160)][int]$Hours = 24, [ValidateRange(1,65536)][int]$MaxMiB = 5120)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Common.ps1"

function Get-RescuePath([string]$Installation, [string]$Id = '') {
    Assert-ArchivePath $Installation
    $parent = [IO.Path]::GetDirectoryName($Installation)
    if (!$Id) { $Id = [guid]::NewGuid().ToString('N') }
    if ($Id -cnotmatch '^[0-9a-f]{32}\z') { throw 'Invalid rescue ID.' }
    $path = Join-Path $parent ('SquashRescue-' + $Id)
    Assert-ArchivePath $path
    return $path
}

function New-RescueProcess([string]$Base, [string]$Python, [string]$Code,
        [ValidateRange(1,2160)][int]$Span = 24, [ValidateRange(1,65536)][int]$Limit = 5120) {
    Assert-ArchivePath $Base
    Assert-ArchivePath $Python
    Assert-ArchivePath $Code
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.FileName = $Python
    $info.WorkingDirectory = $Code
    $info.Arguments = '-E -s -S -B -X utf8 urgent.py --root "' + $Base + '\vault" --hours ' + $Span + ' --max-mib ' + $Limit
    $child = $info.EnvironmentVariables
    $child.Clear()
    $child['SystemRoot'] = $env:SystemRoot
    $child['WINDIR'] = $env:SystemRoot
    $child['PATH'] = [Environment]::SystemDirectory
    $child['TEMP'] = "$Base\tmp"
    $child['TMP'] = "$Base\tmp"
    return $info
}

function ConvertTo-RescueCounts([string]$Report) {
    $counts = [ordered]@{}
    if (!$Report -or $Report.Length -gt 8192) { return $counts }
    try { $parsed = ConvertFrom-Json -InputObject $Report -ErrorAction Stop }
    catch { return $counts }
    if ($parsed -isnot [pscustomobject]) { return $counts }
    foreach ($name in @('eligible','saved','pending','failures','eligible_bytes','transferred_bytes','requests','pages','saved_bytes','budget_hit','verified','inventory_complete','complete')) {
        $field = $parsed.PSObject.Properties[$name]
        if ($null -ne $field -and ($field.Value -is [long] -or $field.Value -is [int]) -and $field.Value -ge 0) {
            $counts[$name] = $field.Value
        }
    }
    return $counts
}

function Invoke-RescueChild([Diagnostics.ProcessStartInfo]$Info, [Security.SecureString]$Secret) {
    if (!$Secret -or !$Secret.Length) { throw 'Chybi token. Pouzij rucni stazeni v prohlizeci.' }
    $process = [Diagnostics.Process]::new()
    try {
        $process.StartInfo = $Info
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secret)
        try {
            $Info.EnvironmentVariables['SEA_TOKEN'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
            if (!$process.Start()) { throw 'Spusteni selhalo.' }
        } finally {
            $Info.EnvironmentVariables.Remove('SEA_TOKEN')
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
        }
        $errDrain = $process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $report = $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        $errDrain.Wait()
        return [pscustomobject]@{ ExitCode = $process.ExitCode; Counts = (ConvertTo-RescueCounts $report) }
    } finally { $process.Dispose() }
}

if (!$Download) {
    Write-Output 'Nahled. Nic se nestahuje ani neinstaluje. Navod bez tokenu najdes ve windows/URGENT.md.'
    return
}
if (!$WithToken -or $env:SEA_TOKEN) {
    throw 'Pouzij prohlizec nebo volbu -WithToken bez zdedene promenne SEA_TOKEN.'
}
$base = Get-RescuePath (Confirm-ArchiveHost) $ResumeId
if ($ResumeId) {
    Assert-ArchiveTree $base
    Assert-ArchiveTree "$base\vault"
    Assert-ArchiveTree "$base\tmp"
} elseif (Test-Path -LiteralPath $base) { throw 'Cil uz existuje.' }
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($base))
if ($drive.AvailableFreeSpace -le (($MaxMiB + 2048) * 1MB)) { throw 'Nedostatek volneho mista.' }
$repo = [IO.Directory]::GetParent($PSScriptRoot).FullName
$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$child = New-RescueProcess $base $python $repo $Hours $MaxMiB
if ($python -match '\\WindowsApps\\') { throw 'Je potreba skutecny python.exe.' }
foreach ($path in @($python, $repo, "$repo\urgent.py", $PSScriptRoot)) {
    Assert-OrdinaryItem ([IO.File]::GetAttributes($path))
}
& $python -I -S -B -c 'import sys; sys.exit(int(sys.version_info < (3, 11)))'
if ($LASTEXITCODE -ne 0) { throw 'Je potreba Python 3.11 nebo novejsi.' }
if (!$ResumeId) {
[void][IO.Directory]::CreateDirectory($base, (New-ArchiveAcl))
Assert-ArchiveTree $base
foreach ($dir in @('vault','tmp')) {
    [void][IO.Directory]::CreateDirectory("$base\$dir", (New-ArchiveAcl))
    Assert-ArchiveTree "$base\$dir"
}
}
Write-Output "Soukroma slozka pro tuto zachranu je $base\vault"
$token = Read-Host -AsSecureString 'Vloz kratkodoby token s opravnenim Actions pouze pro cteni'
try { $result = Invoke-RescueChild $child $token }
finally { $token.Dispose() }
if ($result.Counts.Count) { Write-Output ($result.Counts | ConvertTo-Json -Compress) }
if ($result.ExitCode -eq 0 -and $result.Counts.Contains('saved')) {
    Write-Output "Ulozeno a overeno v tomto vyberu: $($result.Counts['saved'])."
} else {
    throw 'Zachrana neni potvrzena jako uplna. Slozku zachovej a chybejici soubory stahni pres GitHub.'
}
