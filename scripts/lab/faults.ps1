# Inject a real fault into the running lab, or clear it. The lab agent records the ground truth.
# Usage: faults.ps1 -Type congestion -Node upf_1 -Severity 0.7 -Duration 60   |   faults.ps1 -Clear
param(
    [ValidateSet("congestion", "cpu_overload", "packet_loss", "latency_spike", "vnf_degradation")]
    [string]$Type,
    [ValidatePattern("^(gnb|router|upf|app)_[123]$")]
    [string]$Node,
    [ValidateRange(0.05, 1.0)][double]$Severity = 0.7,
    [ValidateRange(10, 900)][int]$Duration = 60,
    [switch]$Clear,
    [string]$AgentUrl = "http://localhost:9200"
)
$headers = @{ "X-Nexus-Lab" = "1" }
if ($Clear) {
    Invoke-RestMethod -Method Post -Uri "$AgentUrl/faults/clear" -Headers $headers -TimeoutSec 20 | ConvertTo-Json -Depth 4
    exit 0
}
if (-not $Type -or -not $Node) { Write-Host "Give -Type and -Node, or -Clear." -ForegroundColor Red; exit 2 }
$body = @{ fault_type = $Type; node_id = $Node; severity = $Severity; duration_s = $Duration } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$AgentUrl/faults" -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 20 | ConvertTo-Json -Depth 4
