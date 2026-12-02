# Open5GS and UERANSIM metric mapping

How NEXUS-5G turns Prometheus answers into its canonical telemetry (T5 units, T6 quality). The code is `backend/app/ingest/open5gs.py`; the table below is generated from the same query strings.

**Status of this document.** The queries use real, documented metric names (Open5GS `fivegs_*` gauges, `node_exporter` interface and host counters). They were exercised with sample Prometheus responses in tests and with a generated placeholder session. They have **not** yet been run against a live Open5GS lab, because the lab can only be run on the student's machine (see `docs/LAB_SETUP.md`). Any difference found in the lab goes into this file and `QUERIES`.

## Coverage

A single-host lab has one UPF and one gNB, so only two of the twelve topology nodes have real data:

| Topology node | Lab component | Emitted |
|---|---|---|
| `upf_1` | Open5GS UPF (`ogstun` tunnel interface) | yes |
| `gnb_1` | UERANSIM gNB and UE (`uesimtun0` tunnel on the UE side) | yes |
| other 10 nodes | no data source in the lab | no frame is emitted (never invented) |

UERANSIM **simulates** the radio. The gNB frame therefore carries tunnel traffic seen at the UE, not physical radio measurements, and `prb_utilization` is unavailable for it. Nothing in the UI calls these values radio measurements.

## Canonical metrics

All queries are Prometheus instant queries (`/api/v1/query`), evaluated once per collector tick (5 s). Rates use a 30 s window, so the first values appear 30 s after traffic starts. Quality: **measured** = read as is, **derived** = computed from counters, **substituted** = a host-wide value standing in for a per-function one, **unavailable** = null.

| Node | Metric | Unit | Source function or interface | Exact query (query id) | Direct or derived | Quality | Available |
|---|---|---|---|---|---|---|---|
| `upf_1` | `throughput_mbps` | Mbps | UPF, `ogstun` interface (Open5GS has no direct throughput gauge) | `(sum(rate(node_network_receive_bytes_total{device="ogstun"}[30s])) + sum(rate(node_network_transmit_bytes_total{device="ogstun"}[30s]))) * 8 / 1e6` (`ogstun_mbps`) | derived | derived | yes, needs node_exporter |
| `upf_1` | `packet_loss` | fraction 0-1 | UPF, `ogstun` drops | `(rx_drop + tx_drop rates) / clamp_min(rx+tx packet rates, 1)` over `ogstun` (`ogstun_loss`) | derived | derived | yes, needs node_exporter; drops only count kernel-level drops |
| `upf_1` | `latency_ms` | ms | blackbox_exporter ICMP probe sent through the tunnel (optional) | `probe_duration_seconds{job="nexus-probe"} * 1000` (`probe_latency_ms`) | direct | measured | only if the probe job is configured (LAB_SETUP step 9); otherwise null |
| `upf_1` | `cpu` | fraction 0-1 | host CPU (node_exporter), not the UPF process | `1 - avg(rate(node_cpu_seconds_total{mode="idle"}[30s]))` (`host_cpu`) | derived | substituted | yes, host-wide: every lab process shares it |
| `upf_1` | `memory` | fraction 0-1 | host memory (node_exporter) | `1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)` (`host_mem`) | derived | substituted | yes, host-wide |
| `upf_1` | `prb_utilization` | fraction | none (UPF is not a radio node) | - | - | unavailable | no |
| `gnb_1` | `throughput_mbps` | Mbps | UE tunnel `uesimtun0` | same as `ogstun_mbps` with `device="uesimtun0"` (`uesimtun_mbps`) | derived | derived | yes, if the UE runs on this host |
| `gnb_1` | `packet_loss` | fraction 0-1 | UE tunnel `uesimtun0` drops | same shape as `ogstun_loss` (`uesimtun_loss`) | derived | derived | yes, if the UE runs on this host |
| `gnb_1` | `cpu`, `memory` | fraction | host | same as `host_cpu`, `host_mem` | derived | substituted | yes, host-wide |
| `gnb_1` | `latency_ms` | ms | none (one probe covers the whole path and is assigned to `upf_1`) | - | - | unavailable | no |
| `gnb_1` | `prb_utilization` | fraction | none: UERANSIM has no PRB model | - | - | unavailable | no |

A value outside its range (a fraction above 1 or any negative number) is stored as null with quality `unavailable`; it is never clamped. A node whose metrics are all null in a sample gets no frame.

## Context queries (shown on the Data sources card, not stored as metrics)

| Id | Query | Meaning |
|---|---|---|
| `amf_registered_ues` | `fivegs_amffunction_rm_registeredsubnbr` | AMF: UEs currently registered |
| `smf_pdu_sessions` | `fivegs_smffunction_sm_sessionnbr` | SMF: active PDU sessions |
| `upf_sessions` | `fivegs_upffunction_upf_sessionnbr` | UPF: active sessions |

"Registered UEs 1, PDU sessions 1" on the Data sources card is the in-app confirmation that the UE attached.

## Prometheus scrape layout expected

- `open5gs-amf`, `open5gs-smf`, `open5gs-upf`: each Open5GS function serves `/metrics` on its own loopback address (defaults 127.0.0.5, 127.0.0.4, 127.0.0.7, port 9090) once `metrics:` is enabled in its YAML.
- `node`: node_exporter on `:9100` (must expose the `ogstun` and `uesimtun0` devices, so run it in the same network namespace as the tunnels).
- `nexus-probe` (optional): blackbox_exporter ICMP probe, job name exactly `nexus-probe`.
- NEXUS-5G reads Prometheus at `PROMETHEUS_URL` (default `http://localhost:9090`).

## Recorded session format (`fixtures/open5gs_session.jsonl`)

Line 1 is a header: `{"type":"header","format":1,"placeholder":bool,"interval_s":5.0,"note":...,"captured_at":...,"prometheus_url":...,"queries":{id: promql}}`. Every other line is `{"type":"sample","t":ISO time,"responses":{query id: raw Prometheus response}}`. Responses are stored raw, so replay runs the same mapping code as live data. Replay re-bases time to "now" and loops, so frames never collide in storage.

The committed file is a **placeholder** (`"placeholder": true`): synthetic values in the real format, generated by `scripts/make_placeholder_session.py`. The UI labels it "Open5GS recorded session (placeholder)" and the Observatory treats it as simulated, not real. Replace it with a real capture: `uv run python ../scripts/capture_open5gs.py --minutes 10` (from `backend/`, lab running).
