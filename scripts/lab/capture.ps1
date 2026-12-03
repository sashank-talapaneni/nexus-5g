# Records the labelled lab dataset into data\lab (lab must be up), or with -Fixture the short real
# session committed as fixtures\open5gs_session.jsonl.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File scripts\lab\capture.ps1 [-Fixture] [-Only N]
param([switch]$Fixture, [int]$Only = 0)
$captureArgs = @()
if ($Fixture) { $captureArgs += "--fixture" }
if ($Only -gt 0) { $captureArgs += @("--only", "$Only") }
Push-Location (Join-Path $PSScriptRoot "..\..\backend")
try {
    uv run python -u ..\scripts\lab\capture.py @captureArgs
    if ($LASTEXITCODE -ne 0) { Write-Host "Capture failed." -ForegroundColor Red; exit 1 }
} finally { Pop-Location }
