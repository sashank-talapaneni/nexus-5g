# Installs WSL2 + Ubuntu with no prompts. Run: powershell -ExecutionPolicy Bypass -File scripts\lab\install_wsl.ps1
# It asks Windows for administrator rights itself (click Yes on the prompt).
$ErrorActionPreference = 'Continue'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host 'Asking for administrator rights... click Yes on the Windows prompt.' -ForegroundColor Yellow
  Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"`"$PSCommandPath`""
  exit
}
try {
  $v = (systeminfo | Select-String 'Virtualization Enabled In Firmware') 2>$null
  if ($v -and $v.ToString() -match 'No') {
    Write-Host 'WARNING: virtualization is turned off in your BIOS/UEFI. WSL cannot run until you enable it (Intel VT-x / AMD SVM). Enable it, then run this script again.' -ForegroundColor Red
  }
} catch {}
Write-Host 'Installing WSL2 with Ubuntu (no prompts)...' -ForegroundColor Cyan
wsl --install -d Ubuntu --no-launch
Write-Host ''
Write-Host 'DONE. Now RESTART WINDOWS (Start > Power > Restart). After the restart, open VS Code and run /stage 7b, then /stage 9.' -ForegroundColor Green
Read-Host 'Press Enter to close this window'
