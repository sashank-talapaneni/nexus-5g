# Checks the Open5GS lab from Windows: WSL, Prometheus, registration and PDU session metrics.
# Usage (repo root): powershell -File scripts\lab\check_lab.ps1 [-PrometheusUrl http://localhost:9090]
param([string]$PrometheusUrl = "http://localhost:9090")

function Query([string]$q) {
    try {
        $r = Invoke-RestMethod -Uri "$PrometheusUrl/api/v1/query" -Method Get -Body @{ query = $q } -TimeoutSec 4
        if ($r.status -eq "success" -and $r.data.result.Count -gt 0) { return [double]$r.data.result[0].value[1] }
        return $null
    } catch { return "ERR: $($_.Exception.Message)" }
}
function Report([string]$name, $value, [string]$hint) {
    if ($value -is [string]) { Write-Host ("[FAIL] {0}: {1}" -f $name, $value) -ForegroundColor Red; return }
    if ($null -eq $value) { Write-Host ("[WARN] {0}: no data. {1}" -f $name, $hint) -ForegroundColor Yellow; return }
    Write-Host ("[ OK ] {0} = {1}" -f $name, $value) -ForegroundColor Green
}

$wsl = (wsl -l -v 2>$null | Out-String) -replace "`0", ""
if ($wsl -match "Ubuntu") { Write-Host "[ OK ] WSL Ubuntu present" -ForegroundColor Green } else { Write-Host "[FAIL] WSL Ubuntu not found (LAB_SETUP step 1)" -ForegroundColor Red }

Report "Prometheus up" (Query "up") "Is Prometheus running? (step 9)"
Report "Registered UEs (AMF)" (Query "fivegs_amffunction_rm_registeredsubnbr") "UE not registered (steps 5-7)"
Report "PDU sessions (SMF)" (Query "fivegs_smffunction_sm_sessionnbr") "No PDU session (step 7)"
Report "UPF sessions" (Query "fivegs_upffunction_upf_sessionnbr") "UPF metrics not scraped (step 4)"
Report "ogstun Mbps" (Query 'sum(rate(node_network_receive_bytes_total{device="ogstun"}[30s])) * 8 / 1e6') "No traffic, or node_exporter cannot see ogstun (steps 8-9)"
Report "Probe latency ms" (Query 'probe_duration_seconds{job="nexus-probe"} * 1000') "Optional probe not configured (step 9)"
