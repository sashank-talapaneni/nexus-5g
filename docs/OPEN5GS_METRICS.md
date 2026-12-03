# Lab metric mapping

How NEXUS-5G turns the lab's Prometheus answers into its canonical telemetry (T5 units, T6 quality). Code: `backend/app/ingest/open5gs.py` (queries and mapping) and `scripts/lab/agent.py` (what is exported). Checked against the running lab; saved real responses are in `backend/tests/fixtures/prometheus_lab_sample.json`.

All 12 nodes of `config/topology.json` report all 6 KPIs, 72 values per tick. The radio is simulated by UERANSIM: nothing here is a physical radio measurement.

## Quality labels
- **measured**: observed directly (a probe that was sent and timed).
- **derived**: computed from the node's own counters.
- **substituted**: a stated stand-in where the node has no real counterpart.
- **unavailable**: null. A value out of range (negative, or a fraction above 1) is stored as null, never clamped.

## Mapping

| KPI | Unit | Query (rates over 10 s) | gNB | router | UPF | app |
|---|---|---|---|---|---|---|
| `latency_ms` | ms | `nexus_node_probe_rtt_ms`: UDP echo round trip over the node's data links | measured | measured | measured | measured |
| `cpu` | 0-1 | `clamp_max(rate(nexus_node_cpu_seconds_total) / nexus_node_cpu_quota_cores, 1)`: cgroup CPU time over the node's quota | derived | substituted [1] | derived | derived |
| `memory` | 0-1 | `nexus_node_memory_bytes / nexus_node_memory_limit_bytes` | derived | substituted [1] | derived | derived |
| `packet_loss` | 0-1 | egress queue drops over offered packets | derived | derived | derived | derived |
| `throughput_mbps` | Mbps | rate of `nexus_node_data_bytes_total` on `acc0` (gNB), `core0` (router), `ogstun` (UPF), `svc0` (app) | derived | derived | derived | derived |
| `prb_utilization` | 0-1 | busiest egress link: `rate(nexus_link_tx_bytes_total) * 8 / nexus_link_rate_bits` | derived [2] | substituted [3] | substituted [3] | substituted [3] |

1. A router is kernel forwarding in a namespace. The cgroup counts only the processes placed in the router node, not the forwarding itself.
2. UERANSIM has no physical resource blocks. This is the use of the simulated link capacity.
3. These nodes have no radio. Link utilisation stands in so the model's sixth input is defined; it is never called PRB measurement in the app.

## Context queries (Data sources card, not stored as metrics)
`sum(fivegs_amffunction_rm_registeredsubnbr)` (AMF: registered UEs), `sum(fivegs_smffunction_sm_sessionnbr)` (SMF: PDU sessions), `sum(fivegs_upffunction_upf_sessionnbr)` (UPF: sessions), `count(up == 1)` (scrape targets up).

## Session format (version 2)
Line 1 is a header (`type`, `format: 2`, `placeholder`, `interval_s`, `captured_at`, `queries`, and for lab sessions `session_id`, `split`, `ground_truth`). Every other line is `{"type":"sample","t":ISO time,"responses":{query id: Prometheus response}}` with only the `node` label kept. `.gz` files are read directly. Replay runs the same mapping code as live data.

`fixtures/open5gs_session.jsonl` is a **real capture** from this lab (healthy, a UPF congestion on `upf_1`, recovery), labelled "Open5GS recorded session" and never "live". Re-record it with `powershell -File scripts\lab\capture.ps1 -Fixture`.

## Limits
- One laptop: every namespace shares the same kernel and CPU, so a heavy fault can slightly disturb other nodes.
- Rates over 10 s lag a change by one or two samples.
- Latency probes cross the node's links; they are not an application's end-to-end latency.
