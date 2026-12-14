#requires -Version 5.1
# Functions only. No disk, network or scheduler operations on import.
function Get-ArchiveHome {
    $profileDir = [Environment]::GetFolderPath('UserProfile')
    $local = [Environment]::GetFolderPath('LocalApplicationData')
    if (!$profileDir -or !$local -or $local -ne "$profileDir\AppData\Local") {
        throw 'A local, non-redirected user profile is required.'
    }
    return "$local\SquashArchiveV1"
}

function Assert-ArchivePath([string]$Path) {
    if ($Path -notmatch '^[A-Za-z]:\\[^\\]' -or
        $Path.Substring(2) -match '[:*?"<>|/%\x00-\x1f]' -or
        $Path -match '(^|\\)(Public|OneDrive[^\\]*|Dropbox[^\\]*|Google Drive|iCloudDrive|\.git)(\\|$)|[ .](\\|$)' -or
        $Path -ne [IO.Path]::GetFullPath($Path)) {
        throw 'Unsafe archive path.'
    }
}

function Assert-OrdinaryItem([System.IO.FileAttributes]$Attributes) {
    if ($Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Reparse points are forbidden.'
    }
}

function Assert-ArchiveAncestors([string]$Path) {
    Assert-ArchivePath $Path
    $here = [IO.Path]::GetPathRoot($Path)
    foreach ($part in @('') + $Path.Substring(3).Split('\')) {
        if ($part) { $here = [IO.Path]::Combine($here, $part) }
        $dir = Get-Item -LiteralPath $here -Force -ErrorAction Stop
        Assert-OrdinaryItem $dir.Attributes
        if (!$dir.PSIsContainer -or (Test-Path -LiteralPath (Join-Path $here '.git')) -or
            ((Test-Path -LiteralPath (Join-Path $here 'HEAD')) -and
             (Test-Path -LiteralPath (Join-Path $here 'objects')))) {
            throw 'The vault must be outside all Git repositories.'
        }
    }
}

function Assert-ArchiveVolume([string]$Type, [string]$Format, $Protection) {
    if ($Type -ne 'Fixed' -or $Format -ne 'NTFS' -or [string]$Protection -cne '1') {
        throw 'A fixed NTFS disk with active BitLocker protection is required.'
    }
}

function Confirm-ArchiveHost {
    if ($PSVersionTable.PSEdition -ne 'Desktop' -or ![Environment]::Is64BitProcess) {
        throw 'Use 64-bit Windows PowerShell 5.1.'
    }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Use an ordinary, non-elevated session.'
    }
    $base = Get-ArchiveHome
    Assert-ArchivePath $base
    Assert-ArchiveAncestors ([IO.Path]::GetDirectoryName($base))
    foreach ($cloud in @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer)) {
        if ($cloud -and ($base + '\').StartsWith($cloud.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Cloud sync is forbidden.'
        }
    }
    $mount = [IO.Path]::GetPathRoot($base)
    $drive = [IO.DriveInfo]::new($mount)
    $shell = New-Object -ComObject Shell.Application
    $status = $shell.NameSpace(17).ParseName($mount).ExtendedProperty('System.Volume.BitLockerProtection')
    Assert-ArchiveVolume $drive.DriveType $drive.DriveFormat $status
    return $base
}

function New-ArchiveAcl {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($user)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($user, [Security.Principal.SecurityIdentifier]::new('S-1-5-18'))) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    return $acl
}

function Assert-ArchiveAcl([Security.AccessControl.DirectorySecurity]$Acl) {
    $sid = [Security.Principal.SecurityIdentifier]
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $rules = @($Acl.GetAccessRules($true, $true, $sid))
    if (!$Acl.AreAccessRulesProtected -or $Acl.GetOwner($sid).Value -ne $user -or $rules.Count -ne 2) {
        throw 'Unsafe vault permissions.'
    }
    $expected = @($user, 'S-1-5-18')
    foreach ($rule in $rules) {
        $id = $rule.IdentityReference.Value
        if ($id -notin $expected -or $rule.AccessControlType -ne 'Allow' -or
            $rule.FileSystemRights -ne 'FullControl' -or [int]$rule.InheritanceFlags -ne 3 -or
            [int]$rule.PropagationFlags -ne 0) { throw 'Unexpected vault access rule.' }
        $expected = @($expected | Where-Object { $_ -ne $id })
    }
}

function Assert-ArchiveTree([string]$Path) {
    Assert-ArchiveAncestors $Path
    Assert-ArchiveAcl ([IO.Directory]::GetAccessControl($Path))
    $queue = [Collections.Generic.Stack[string]]::new()
    $queue.Push($Path)
    while ($queue.Count) {
        foreach ($item in [IO.DirectoryInfo]::new($queue.Pop()).EnumerateFileSystemInfos()) {
            Assert-OrdinaryItem $item.Attributes
            if ($item.Attributes -band [IO.FileAttributes]::Directory) { $queue.Push($item.FullName) }
        }
    }
}

function Assert-ArchiveFileRules([Security.AccessControl.FileSecurity]$Acl) {
    $sid = [Security.Principal.SecurityIdentifier]
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ($Acl.GetOwner($sid).Value -ne $user) { throw 'Unexpected private file owner.' }
    $ownerAllowed = $false
    foreach ($rule in $Acl.GetAccessRules($true, $true, $sid)) {
        if ($rule.AccessControlType -ne 'Allow') { continue }
        $id = $rule.IdentityReference.Value
        if ($id -ne $user -and $id -ne 'S-1-5-18') { throw 'Private file grants unrelated access.' }
        if ($id -eq $user) { $ownerAllowed = $true }
    }
    if (!$ownerAllowed) { throw 'Missing owner access.' }
}

function Assert-ArchivePrivateFile([string]$Path) {
    Assert-ArchivePath $Path
    Assert-OrdinaryItem ([IO.File]::GetAttributes($Path))
    Assert-ArchiveFileRules ([IO.File]::GetAccessControl($Path))
}

function Assert-ArchiveProgram([string]$Path, [ValidateSet('python.exe','git.exe')][string]$Name) {
    Assert-ArchivePath $Path
    if ([IO.Path]::GetFileName($Path) -ne $Name -or $Path.Contains(';') -or
        $Path -match '\\WindowsApps\\') { throw 'Unexpected executable.' }
    if (![IO.File]::Exists($Path)) { throw 'Missing executable.' }
    Assert-OrdinaryItem ([IO.File]::GetAttributes($Path))
    $parent = [IO.Directory]::GetParent($Path)
    while ($null -ne $parent) {
        Assert-OrdinaryItem $parent.Attributes
        $parent = $parent.Parent
    }
}

function New-ArchiveProcess([string]$Base, [string]$Python, [string]$Git, [ValidateSet('sync','verify')]$Operation, [bool]$Authenticated, [ValidateRange(0,65536)][int]$MaxMiB = 65536) {
    Assert-ArchivePath $Base
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.FileName = $Python
    $start.WorkingDirectory = "$Base\app"
    $start.Arguments = '-E -s -S -B -X utf8 archive.py ' + $Operation + ' --root "' + $Base + '\vault"'
    if ($Operation -eq 'sync') {
        $limit = if ($Authenticated) { 750 } else { 45 }
        $start.Arguments += " --requests $limit --max-mib $MaxMiB"
    }
    $child = $start.EnvironmentVariables
    $child.Clear()
    $child['SystemRoot'] = $env:SystemRoot
    $child['WINDIR'] = $env:SystemRoot
    $child['PATH'] = [IO.Path]::GetDirectoryName($Git) + ';' + [Environment]::SystemDirectory
    $child['TEMP'] = "$Base\tmp"
    $child['TMP'] = "$Base\tmp"
    $child['GIT_TERMINAL_PROMPT'] = '0'
    return $start
}

function Invoke-ArchiveProcess([Diagnostics.ProcessStartInfo]$StartInfo, [string]$CredentialFile) {
    $process = [Diagnostics.Process]::new()
    try {
        $process.StartInfo = $StartInfo
        if ($CredentialFile) {
            $secure = ConvertTo-SecureString -String ([IO.File]::ReadAllText($CredentialFile))
            try {
                $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
                try {
                    $StartInfo.EnvironmentVariables['SEA_TOKEN'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
                } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
            } finally { $secure.Dispose() }
        }
        try {
            if (!$process.Start()) { throw 'Collector launch failed.' }
        } finally { $StartInfo.EnvironmentVariables.Remove('SEA_TOKEN') }
        $outDrain = $process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        $errDrain = $process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $process.WaitForExit()
        $outDrain.Wait()
        $errDrain.Wait()
        return $process.ExitCode
    } finally { $process.Dispose() }
}

function New-ArchiveSchedule([string]$Base) {
    Assert-ArchivePath $Base
    $who = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $argsText = '-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "' + $Base + '\app\Run.ps1" -Scheduled'
    $action = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument $argsText -WorkingDirectory "$Base\app"
    $login = New-ScheduledTaskTrigger -AtLogOn -User $who
    $clock = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 6)
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 5)
    $principal = New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Limited
    return New-ScheduledTask -Action $action -Trigger @($login, $clock) -Settings $settings -Principal $principal
}
