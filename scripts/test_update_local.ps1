# Test local du flux update sans deploy GitHub.
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\test_update_local.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\test_update_local.ps1 -Version 1.0.13 -PortableZip dist\SlotKeeper-portable.zip

param(
    [string]$Version = "9.9.9",
    [int]$Port = 8765,
    [string]$PortableZip = "",
    [string]$TargetDir = "",
    [switch]$DryRunOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = "py"
try { & $Py -3.13 -c "import sys; print(sys.executable)" | Out-Null } catch { $Py = "python" }

$ServeArgs = @("scripts\local_update_server.py", "--version", $Version, "--port", "$Port")
if ($PortableZip -and (Test-Path $PortableZip)) {
    $ServeArgs += @("--portable", $PortableZip)
} else {
    $ServeArgs += "--dummy"
}

Write-Host "Starting local update server on port $Port..."
$server = Start-Process -FilePath $Py -ArgumentList (@("-3.13") + $ServeArgs) -PassThru -WindowStyle Minimized
Start-Sleep -Seconds 1

$base = "http://127.0.0.1:$Port"
$env:SLOTKEEPER_UPDATE_BASE_URL = $base
$env:SLOTKEEPER_ALLOW_UPDATE_IN_DEV = "1"
$env:SLOTKEEPER_UPDATE_ALLOW_SMALL = "1"

if (-not $TargetDir) {
    $TargetDir = Join-Path $env:TEMP "SlotKeeperUpdateTest"
}
New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
# Cible factice pour dry-run (ne touche pas l'install réelle)
$dummyExe = Join-Path $TargetDir "SlotKeeper.exe"
if (-not (Test-Path $dummyExe)) {
    [System.IO.File]::WriteAllBytes($dummyExe, [System.Text.Encoding]::UTF8.GetBytes("old-slotkeeper"))
}
$env:SLOTKEEPER_UPDATE_TARGET_DIR = $TargetDir

Write-Host "UPDATE_BASE_URL=$base"
Write-Host "UPDATE_TARGET_DIR=$TargetDir"
Write-Host ""
Write-Host "Smoke test fetch_update_info..."
& $Py -3.13 -c @"
import os, sys
sys.path.insert(0, r'$Root')
from core.updater import fetch_update_info, _write_apply_script, resolve_update_target
from pathlib import Path
info = fetch_update_info()
assert info is not None, 'feed None'
assert info.latest_version == '$Version', info.latest_version
print('OK feed', info.latest_version, info.portable_url)
prepared = Path(os.environ['LOCALAPPDATA']) / 'SlotKeeper' / 'updates' / 'prepared-dry'
prepared.mkdir(parents=True, exist_ok=True)
(prepared / 'SlotKeeper.exe').write_bytes(b'new-slotkeeper-binary')
script = _write_apply_script(
    prepared_dir=prepared,
    staged_setup=None,
    target_exe=resolve_update_target(),
    app_pid=os.getpid(),
    new_version='$Version',
)
print('OK apply script', script)
print(script.read_text(encoding='mbcs', errors='replace')[:500])
"@

if (-not $DryRunOnly) {
    Write-Host ""
    Write-Host "Launching SlotKeeper (dev) with update env..."
    Write-Host "Use tray menu > Check for updates"
    & $Py -3.13 main.py
}

Write-Host "Stopping local server (PID $($server.Id))..."
Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
Write-Host "Done."
