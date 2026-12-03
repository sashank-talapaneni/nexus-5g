# Checks the lab from Windows: WSL, Prometheus, the lab agent, registration, PDU sessions, traffic.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File scripts\lab\check_lab.ps1
param([string]$PrometheusUrl = "http://localhost:9090", [string]$AgentUrl = "http://localhost:9200")
$env:WSL_UTF8 = "1"
$script:failed = 0

function Report([bool]$ok, [string]$text) {
    if ($ok) { Write-Host "[ OK ] $text" -ForegroundColor Green }
    else { Write-Host "[FAIL] $text" -ForegroundColor Red; $script:failed++ }
}
function Query([string]$q) {
    try {
        $r = Invoke-RestMethod -Uri "$PrometheusUrl/api/v1/query" -Method Get -Body @{ query = $q } -TimeoutSec 4
        if ($r.status -eq "success" -and $r.data.result.Count -gt 0) { return [double]$r.data.result[0].value[1] }
    } catch { }
    return $null
}

$wsl = (wsl -l -v 2>$null | Out-String) -replace "`0", ""
Report ($wsl -match "Ubuntu\s+Running") "WSL Ubuntu running"
$up = Query "count(up == 1)"
Report ($null -ne $up) "Prometheus answers at $PrometheusUrl ($up targets up)"
try {
    $s = Invoke-RestMethod -Uri "$AgentUrl/status" -TimeoutSec 15
    foreach ($svc in $s.services) { Report $svc.up "service $($svc.name)" }
    foreach ($n in $s.slices) {
        Report ($n.registered -and $n.pdu_session) ("slice {0} {1}: registered={2} pdu_session={3} {4} {5} {6} Mbps" -f `
                $n.slice, $n.name, $n.registered, $n.pdu_session, $n.tunnel, $n.ue_address, $n.traffic_mbps)
        Report ($n.traffic_mbps -gt 0.1) ("slice {0} {1}: user data arriving at the UE ({2} Mbps down)" -f $n.slice, $n.name, $n.traffic_mbps)
    }
} catch {
    Report $false "lab agent at $AgentUrl is not answering (run scripts\lab\up.ps1)"
}
$kpis = Query "count(nexus_node_probe_rtt_ms)"
Report ($kpis -eq 12) "latency probes answering for $kpis of 12 nodes"
if ($script:failed -gt 0) { Write-Host "$($script:failed) check(s) failed." -ForegroundColor Red; exit 1 }
Write-Host "Lab checks passed."
