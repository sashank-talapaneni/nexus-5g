# One command to bring the lab up (installs the software on first run).
# Usage (repo root): powershell -ExecutionPolicy Bypass -File scripts\lab\up.ps1
. (Join-Path $PSScriptRoot "common.ps1")
Start-KeepAlive
if (-not (Test-LabInstalled)) {
    Write-Host "First run: installing MongoDB, Open5GS, UERANSIM and Prometheus (about 10 minutes)..."
    if ((Invoke-Lab "install.sh") -ne 0) { Write-Host "Install failed." -ForegroundColor Red; exit 1 }
}
$code = Invoke-Lab "up.sh"
if ($code -ne 0) { Write-Host "The lab did not come up completely." -ForegroundColor Red }
exit $code
