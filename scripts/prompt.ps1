# Copies a prompt to the clipboard. Usage: .\scripts\prompt.ps1 stage-1   (also: stage-0a, stage-0b, stage-2 ... stage-7, resume, audit)
param([Parameter(Mandatory=$true)][string]$Name)
$f = Join-Path $PSScriptRoot "..\docs\prompts\$Name.md"
if(-not (Test-Path $f)){ Write-Host "No such prompt: $Name" -ForegroundColor Red; exit 1 }
Get-Content $f -Raw | Set-Clipboard
Write-Host "Copied $Name to the clipboard. Paste it into Claude Code." -ForegroundColor Green
