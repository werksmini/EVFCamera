<#
EVFCamera -> PC photo sync. Copies new photos (JPEG and DNG) from the Pi into date folders:
    G:\Photos\PiCamEVF\2026-12-27\20261227_011704.jpg

Nothing is ever deleted, on the Pi or the PC. Safe to run as often as you like: files already
copied (same name and size) are skipped, a half-copied file is copied again, and if the Pi is
off or out of range the script just exits. A log is kept in <Dest>\sync.log.

Run by hand:   powershell -ExecutionPolicy Bypass -File pc_sync.ps1
Desktop shortcut: see install_pc_sync.ps1.  Needs SSH key login to the Pi (no password).
#>
param(
    [string]$PiHost    = "parker@192.168.0.229",
    [string]$RemoteDir = "evfpi/photos",           # relative to the Pi user's home
    [string]$Dest      = "G:\Photos\PiCamEVF",
    [int]$SettleSec    = 15,                        # skip files written in the last few seconds
    [switch]$Pause                                  # keep the window open at the end (desktop shortcut)
)
$ErrorActionPreference = "Continue"     # "Stop" turns ssh warnings on stderr into errors in Windows PowerShell
$ssh = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=5")
$log = Join-Path $Dest "sync.log"

function Finish($msg) {
    if ($msg) { Write-Host $msg }
    if ($Pause) { Write-Host ""; Read-Host "Press Enter to close" | Out-Null }
    exit 0
}

function Log($msg) {
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $msg
    Write-Host $line
    Add-Content -Path $log -Value $line
}

if (-not (Test-Path $Dest)) { New-Item -ItemType Directory -Path $Dest -Force | Out-Null }

# One SSH call: the Pi's clock, then every photo as name <tab> size <tab> modified time.
$cmd = "cd ~/$RemoteDir 2>/dev/null && date +%s && find . -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.dng' \) -printf '%f\t%s\t%T@\n'"
$listing = @(& ssh @ssh $PiHost $cmd 2>$null)
if ($LASTEXITCODE -ne 0 -or $listing.Count -eq 0) { Finish "Camera not found at $PiHost (is it on and on this network?)" }
$now = [double]$listing[0]

$todo = @()
foreach ($row in ($listing | Select-Object -Skip 1)) {
    $name, $size, $mtime = $row -split "`t"
    if (-not $name -or ($now - [double]$mtime) -lt $SettleSec) { continue }
    if ($name -notmatch '^(\d{4})(\d{2})(\d{2})_') { $day = "undated" } else { $day = "$($matches[1])-$($matches[2])-$($matches[3])" }
    $target = Join-Path (Join-Path $Dest $day) $name
    $have = Get-Item -LiteralPath $target -ErrorAction SilentlyContinue
    if ($have -and $have.Length -eq [long]$size) { continue }
    $todo += [pscustomobject]@{ Name = $name; Day = $day; Target = $target }
}
if ($todo.Count -eq 0) { Finish "Up to date: no new photos." }

Log "copying $($todo.Count) new file(s) from $PiHost"
$incoming = Join-Path $Dest ".incoming"
New-Item -ItemType Directory -Path $incoming -Force | Out-Null
$copied = 0
for ($i = 0; $i -lt $todo.Count; $i += 40) {        # batches keep the command line short
    $batch = $todo[$i..([Math]::Min($i + 39, $todo.Count - 1))]
    $sources = $batch | ForEach-Object { "${PiHost}:$RemoteDir/$($_.Name)" }
    & scp -q @ssh -p @sources $incoming 2>&1 | ForEach-Object { Log "scp: $_" }
    foreach ($f in $batch) {
        $tmp = Join-Path $incoming $f.Name
        if (-not (Test-Path -LiteralPath $tmp)) { Log "missed $($f.Name)"; continue }
        New-Item -ItemType Directory -Path (Split-Path $f.Target) -Force | Out-Null
        Move-Item -LiteralPath $tmp -Destination $f.Target -Force
        $copied++
    }
}
Log "done: $copied copied"
Finish "Photos are in $Dest"
