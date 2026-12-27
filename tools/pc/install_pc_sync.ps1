<#
Sets up on-demand photo sync from the EVFCamera Pi to this PC: a "Sync EVF Camera" shortcut
on the desktop. Nothing runs on a schedule. Run once in PowerShell from the folder holding these two scripts:

    powershell -ExecutionPolicy Bypass -File install_pc_sync.ps1
    powershell -ExecutionPolicy Bypass -File install_pc_sync.ps1 -Remove     # undo

It (1) makes an SSH key if you don't have one and puts it on the Pi (asks for the Pi password
once), (2) copies pc_sync.ps1 to %LOCALAPPDATA%\EVFCamera, (3) adds the desktop shortcut
(and removes the old 5-minute task if an earlier version added it), and (4) runs it once.
#>
param(
    [string]$PiHost  = "parker@192.168.0.229",
    [string]$Dest    = "G:\Photos\PiCamEVF",
        [switch]$Remove
)
$ErrorActionPreference = "Continue"     # "Stop" turns ssh warnings on stderr into errors in Windows PowerShell
$taskName = "EVFCamera photo sync"
$home_dir = Join-Path $env:LOCALAPPDATA "EVFCamera"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "Sync EVF Camera.lnk") -ErrorAction SilentlyContinue
    Write-Host "Removed the desktop shortcut. Photos already copied stay in $Dest."
    exit 0
}

# 1. SSH key login, so the sync never needs a password.
$key = Join-Path $env:USERPROFILE ".ssh\id_ed25519"
if (-not (Test-Path $key)) {
    Write-Host "Making an SSH key: press Enter twice at the passphrase prompts (no passphrase)."
    New-Item -ItemType Directory -Path (Split-Path $key) -Force | Out-Null
    & ssh-keygen -t ed25519 -f $key
}
& ssh -o BatchMode=yes -o ConnectTimeout=5 $PiHost "true" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Putting the key on the Pi: enter the Pi password once."
    # The key goes in the command, not through a pipe: Windows ssh would read piped text as the password.
    $pub = (Get-Content "$key.pub" -Raw).Trim()
    & ssh $PiHost "mkdir -p ~/.ssh && chmod 700 ~/.ssh && grep -qxF '$pub' ~/.ssh/authorized_keys 2>/dev/null || echo '$pub' >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys"
    & ssh -o BatchMode=yes -o ConnectTimeout=5 $PiHost "true"
    if ($LASTEXITCODE -ne 0) { Write-Error "Key login to $PiHost still fails; is the Pi on and the address right?"; exit 1 }
}
Write-Host "Key login to $PiHost works."

# 2. Install the sync script.
New-Item -ItemType Directory -Path $home_dir -Force | Out-Null
Copy-Item (Join-Path $PSScriptRoot "pc_sync.ps1") $home_dir -Force
$script = Join-Path $home_dir "pc_sync.ps1"

# 3. No schedule: sync only when you ask. Remove the old 5-minute task if an earlier version made it,
#    and put a "Sync EVF Camera" shortcut on the desktop.
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Sync EVF Camera.lnk"
$sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sh.TargetPath = "powershell.exe"
$sh.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -PiHost `"$PiHost`" -Dest `"$Dest`" -Pause"
$sh.IconLocation = "shell32.dll,302"
$sh.Description = "Copy new photos from the EVFCamera Pi to $Dest"
$sh.Save()
Write-Host "Desktop shortcut: $lnk"

# 4. First run now.
& powershell -NoProfile -ExecutionPolicy Bypass -File $script -PiHost $PiHost -Dest $Dest
