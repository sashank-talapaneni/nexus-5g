# Evaluation log

Numbers come from `scripts/eval_*.py`. Held-out seeds only (T43).

### Detection, 2026-12-02 08:50 UTC (held-out seeds 9001..9003, 183 scenarios)

| Metric (tick level unless noted) | Threshold baseline | Heuristic (`heuristic_fallback`) | Target |
|---|---|---|---|
| F1 | 0.747 | 0.986 | >= 0.85 |
| Precision / recall | 1.000 / 0.596 | 0.998 / 0.974 | |
| False-positive rate | 0.000 | 0.005 | <= 0.05 |
| ROC-AUC (max node score) | n/a (binary) | 0.994 | >= 0.95 |
| Scenarios detected / missed | 122 / 58 | 180 / 0 | |
| Fault-to-alert median / p95 (s, sim time) | 5.000 / 80.000 | 5.000 / 10.000 | <= 5 |
| Share of faults alerted within 5 s | 0.361 | 0.622 | |
| Strict per-node F1 (T37, neighbours count as false) | 0.451 | 0.345 | reported only |

Recall by fault type (heuristic, scenario level): congestion 1.00, cpu_overload 1.00, latency_spike 1.00, packet_loss 1.00, vnf_degradation 1.00

### Localisation, 2026-12-02 08:51 UTC (held-out seeds 9001..9003, 180 fault scenarios)

| Subset | Scenarios | Method top-1 | Method top-3 | Highest-risk top-1 | Highest-risk top-3 |
|---|---|---|---|---|---|
| All (includes masked downstream) | 180 | 1.000 | 1.000 | 0.872 | 0.944 |
| Downstream looks worse (gain >= 1.5) | 85 | 1.000 | 1.000 | 0.800 | 0.906 |
| No masking (gain 1.0) | 95 | 1.000 | 1.000 | 0.937 | 0.979 |

Top-1 by source node type (method / baseline): app 1.00/1.00 (n=45), gnb 1.00/0.91 (n=45), router 1.00/0.82 (n=45), upf 1.00/0.76 (n=45)

Top-1 by fault type (method / baseline): congestion 1.00/1.00, cpu_overload 1.00/1.00, latency_spike 1.00/0.50, packet_loss 1.00/0.92, vnf_degradation 1.00/0.94

Scenarios with no incident opened: 0. Targets (DECISIONS.md Part 4): top-1 >= 0.80, top-3 >= 0.95, must beat the highest-risk baseline.
Result: top-1 PASS, top-3 PASS, beats baseline PASS.


> Note (Stage 2): the simulator's propagation delays are deterministic and faults are clean, so these held-out numbers are easy ones. They show the method works on simulated faults and beats the baselines; they do not predict performance on real network data.

### Localisation, 2026-12-02 09:46 UTC (held-out seeds 9001..9003, 180 fault scenarios)

| Subset | Scenarios | Method top-1 | Method top-3 | Highest-risk top-1 | Highest-risk top-3 |
|---|---|---|---|---|---|
| All (includes masked downstream) | 180 | 1.000 | 1.000 | 0.872 | 0.944 |
| Downstream looks worse (gain >= 1.5) | 85 | 1.000 | 1.000 | 0.800 | 0.906 |
| No masking (gain 1.0) | 95 | 1.000 | 1.000 | 0.937 | 0.979 |

Top-1 by source node type (method / baseline): app 1.00/1.00 (n=45), gnb 1.00/0.91 (n=45), router 1.00/0.82 (n=45), upf 1.00/0.76 (n=45)

Top-1 by fault type (method / baseline): congestion 1.00/1.00, cpu_overload 1.00/1.00, latency_spike 1.00/0.50, packet_loss 1.00/0.92, vnf_degradation 1.00/0.94

Scenarios with no incident opened: 0. Targets (DECISIONS.md Part 4): top-1 >= 0.80, top-3 >= 0.95, must beat the highest-risk baseline.
Result: top-1 PASS, top-3 PASS, beats baseline PASS.

