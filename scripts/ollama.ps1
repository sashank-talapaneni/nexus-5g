# One command for the local reasoner: install Ollama if missing, start it and pull the model.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1
param([string]$Model = $(if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { "qwen2.5:3b" }))
$ErrorActionPreference = "Stop"

function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $local = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $local) { return $local }
    return $null
}

function Test-Server {
    try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 2 | Out-Null; return $true }
    catch { return $false }
}

$ollama = Find-Ollama
if (-not $ollama) {
    Write-Host "Installing Ollama with winget..."
    winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
    $ollama = Find-Ollama
    if (-not $ollama) { Write-Host "Ollama was not found after installing." -ForegroundColor Red; exit 1 }
}
if (-not (Test-Server)) {
    Write-Host "Starting the Ollama server..."
    Start-Process $ollama -ArgumentList serve -WindowStyle Hidden
    foreach ($i in 1..30) { if (Test-Server) { break }; Start-Sleep -Seconds 1 }
    if (-not (Test-Server)) { Write-Host "The server did not answer." -ForegroundColor Red; exit 1 }
}
& $ollama pull $Model
if ($LASTEXITCODE -ne 0) { Write-Host "Could not pull $Model." -ForegroundColor Red; exit 1 }
Write-Host "Ready: $Model at http://127.0.0.1:11434. NEXUS-5G uses it automatically." -ForegroundColor Green
