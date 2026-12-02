# Records a real session into fixtures\open5gs_session.jsonl (lab must be running).
# Usage (repo root): powershell -File scripts\lab\capture.ps1 -Minutes 10
param([double]$Minutes = 10, [string]$PrometheusUrl = "http://localhost:9090")
Push-Location (Join-Path $PSScriptRoot "..\..\backend")
try {
    uv run python ..\scripts\capture_open5gs.py --url $PrometheusUrl --minutes $Minutes
    if ($LASTEXITCODE -ne 0) { Write-Host "Capture failed; the existing fixture was not changed." -ForegroundColor Red; exit 1 }
} finally { Pop-Location }
