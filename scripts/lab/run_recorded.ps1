# Starts NEXUS-5G on the recorded Open5GS session (no lab needed).
# Usage (repo root): powershell -File scripts\lab\run_recorded.ps1
$env:DATA_SOURCE = "open5gs_recorded"
python (Join-Path $PSScriptRoot "..\dev.py")
