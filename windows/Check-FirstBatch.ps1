#requires -Version 5.1
# Standalone offline integrity check. Never open or unpack the files.
[CmdletBinding()]
param([string]$Folder = "$env:LOCALAPPDATA\SquashZachrana-46313646732", [switch]$FunctionsOnly)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-BatchDigest([string]$Path, [int]$ExpectedCount, [long]$ExpectedBytes) {
    $directory = Get-Item -LiteralPath $Path -Force
    if (!$directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Invalid directory.'
    }
    $files = @($directory.EnumerateFileSystemInfos())
    if ($files.Count -ne $ExpectedCount) { throw 'Check the number of files.' }
    $total = 0L
    foreach ($f in $files) {
        if ($f.Attributes -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::Directory)) {
            throw 'Unexpected directory or link.'
        }
        $total += $f.Length
    }
    if ($total -ne $ExpectedBytes) { throw 'Check the total byte count.' }
    [string[]]$hashes = @(foreach ($f in $files) {
        (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    })
    [array]::Sort($hashes, [StringComparer]::Ordinal)
    $payload = [Text.Encoding]::ASCII.GetBytes([string]::Join([char]10,$hashes))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($payload)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

if ($FunctionsOnly) { return }
if ((Get-BatchDigest $Folder 18 474512) -cne '25cd30519b6f40440ea3f80a9db5d6e2212cb2995f724b280aef76c7a9e0fe98') {
    throw 'Hash mismatch. Keep files isolated.'
}
Write-Output 'OK 18/18 SHA-256. Keep files closed. Integrity is not a safety check.'
