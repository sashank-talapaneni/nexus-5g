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

### Stage 4 model evaluation, 2026-12-02 12:41 UTC (held-out test split, seeds 9001..9003, 183 scenarios, model `gru_v1-e51f1fb3`)

Tick-level detection through the real engine (hysteresis alerts). Simulator data only; not evidence for real networks.

| Metric | Threshold baseline | Heuristic (`heuristic_fallback`) | GRU (`temporal_gru`) | Target |
|---|---|---|---|---|
| F1 | 0.747 | 0.986 | 0.998 | >= 0.85 |
| Precision / recall | 1.000 / 0.596 | 0.998 / 0.974 | 1.000 / 0.997 | |
| False-positive rate | 0.000 | 0.005 | 0.000 | <= 0.05 |
| ROC-AUC (max node score) | 0.798 (binary) | 0.994 | 0.999 | >= 0.95 |
| Fault-to-alert median / p95 (s, sim time) | 5.000 / 80.000 | 5.000 / 10.000 | 0.000 / 5.000 | <= 5 |
| Scenarios missed | 58 | 0 | 0 | |
| Inference latency per window, median / p95 (ms, CPU) | 0.014 / 0.024 | 0.295 / 0.486 | 2.746 / 3.699 | reported |

The GRU beats the best baseline by +0.012 F1: FAIL. The GRU is ahead, but by less than the 0.03 F1 the target requires; the heuristic baseline is already near the ceiling on this easy simulator, so the GRU did not clearly help detection.

Per fault type (tick-level F1 / recall / FPR within that fault type's scenarios):

| Fault type | Threshold | Heuristic | GRU |
|---|---|---|---|
| congestion (36 scenarios) | 0.941 / 0.889 / 0.000 | 0.988 / 0.980 / 0.010 | 1.000 / 1.000 / 0.000 |
| cpu_overload (36 scenarios) | 0.420 / 0.266 / 0.000 | 0.981 / 0.962 / 0.000 | 0.995 / 0.990 / 0.001 |
| latency_spike (36 scenarios) | 0.754 / 0.605 / 0.000 | 0.990 / 0.983 / 0.007 | 1.000 / 1.000 / 0.001 |
| packet_loss (36 scenarios) | 0.997 / 0.993 / 0.000 | 0.991 / 0.981 / 0.000 | 0.998 / 0.995 / 0.000 |
| vnf_degradation (36 scenarios) | 0.326 / 0.195 / 0.000 | 0.979 / 0.964 / 0.011 | 0.999 / 0.997 / 0.000 |

Window level (GRU, no hysteresis, 145719 labelled test windows): precision 0.997, recall 0.996, F1 0.996, FPR 0.001, ROC-AUC 1.000. By fault type F1: congestion 1.000, cpu_overload 0.989, packet_loss 1.000, vnf_degradation 0.999, latency_spike 0.992.

Localisation with the GRU scorer (top-1 / top-3 / highest-risk baseline top-1): 1.000 / 1.000 / 0.756; with the heuristic: 1.000 / 1.000 / 0.872. Targets: top-1 >= 0.80, top-3 >= 0.95, beat the baseline.

Conformal calibration: 102969 calibration windows (target >= 1,000), 90% target, q = 0.00044, measured coverage on 145719 held-out test windows = 90.7% (target 87 to 93%: PASS); by class: fault 96.3%, clean 89.2%; mean interval width 0.00055. The interval covers the 0/1 window label. The width is tiny because the model is very sharp on this easy simulator; it would widen on harder data.


### Stage 4 forecast evaluation (held-out seeds 9101-9103 for controlled degradations, 9001-9003 for mixed step faults)

Method: damped linear trend on real timestamps (24 samples, tau 1200 s, extrapolated only when both window halves show the trend); persistence = last observed value. Error pooled over latency, packet loss and PRB utilisation, each divided by its slice SLA limit. Parameters were chosen on development seeds 1-3 only. Detection AUC is not used as forecast evidence.

| Set | Improvement vs persistence at +1 / +3 / +5 min | Target |
|---|---|---|
| Controlled gradual degradations (ramp 5-10 min) | +1 min 51.0%, +3 min 36.9%, +5 min 15.8% | >= 10% each: PASS |
| Mixed abrupt step faults | +1 min -0.8%, +3 min -1.6%, +5 min -2.4% | reported only; a trend cannot anticipate a step, and it is slightly worse than persistence |

Latency alone at +5 min on the controlled set: trend 8.20 ms vs persistence 8.22 ms (about equal); the pooled pass comes mainly from +1 and +3 min and from packet loss.

Time to breach (forecast issued 120 s and 180 s before a mid-ramp SLA breach, degradation peak >= 1.25x limit, 24 samples of degradation observed): 17 of 31 within +/-60 s = 55%, target >= 70%: **FAIL**. The estimate runs late when the ramp curves or flattens near the limit. Not tuned further on held-out data.


### 2026-12-03 Stage 7b: ablations, performance, coverage (new results; earlier numbers above unchanged)

- Ablations (held-out): scorer GRU 0.998 vs heuristic 0.986 vs threshold 0.747; topology context 30/30 vs 28/30 correct cause and node; retrieved incidents 30/30 vs 30/30 (no accuracy benefit, confidence 0.91 vs 0.70, gate permits 13 vs 4); safety gate 26/26 unsafe cases and 15/15 shared-router incidents would pass without it, 0/14 valid cases wrongly blocked.
- Performance (7 runs, median / p95): ingestion 279 / 323 frames/s; fault to alert 0 / 0 s; diagnosis 10 / 19 ms; injection to audit 15 / 15 s (Demo A); end to end 220 / 390 ms; CPU 122 / 143%; memory 388 / 400 MB; UI update 33 / 38 ms over 60 frames.
- Coverage: safety 100.0%, ingestion 94.4%, scoring 95.4% (80.6% before new tests), rest 97.1%, whole 96.3%; 457 pytest.
- Unchanged and still missed: GRU +0.012 vs +0.03, time to breach 55% vs 70%, injection-to-audit p95 25 s vs 15 s.

### Lab evaluation (Stage 9), 2026-12-03 09:37 UTC

Held-out lab test split: 12 real sessions (10 faults, 2 healthy). Tick level through the real engine. A small sample: one session moves a rate by about 0.1.

| Metric | Threshold | Heuristic | GRU (simulation-trained) | GRU (lab fine-tuned) |
|---|---|---|---|---|
| F1 (tick) | 0.670 | 0.768 | 0.670 | 0.729 |
| Precision / recall | 1.000 / 0.504 | 1.000 / 0.624 | 1.000 / 0.504 | 0.577 / 0.992 |
| False-positive rate | 0.000 | 0.000 | 0.000 | 0.843 |
| ROC-AUC | 0.752 | 0.836 | 0.840 | 0.903 |
| Sessions missed | 4 | 3 | 4 | 0 |
| Fault-to-alert median (s) | 10 | 5 | 8 | 0 |
| Localisation Top-1 | 0.60 | 0.60 | 0.50 | 0.30 |
| Localisation Top-3 | 0.70 | 0.70 | 0.60 | 0.50 |
| Highest-risk baseline Top-1 | 0.60 | 0.60 | 0.30 | 0.40 |
| Window F1 | n/a | n/a | 0.710 | 0.702 |
| Conformal coverage (90% target) | n/a | n/a | 0.038 | 0.885 |
| Mean interval width | n/a | n/a | 0.001 | 0.776 |
| Diagnosis correct cause and node | 5/10 | 5/10 | 4/10 | 2/10 |
| Diagnosis fault type / node | 6 / 6 | 6 / 6 | 5 / 5 | 3 / 2 |
| Injection to audit p95 (s) | 25 | 25 | 35 | 20 |

Model used by the app for lab sources: lab fine-tuned GRU (chosen on the val split).

Note on the lab run above (kept as measured): the fine-tuned model alerted on 84% of healthy ticks.
Cause: the training class weight (about 14.5) shifted clean-window scores to a median of 0.31, above the
engine's 0.3 clear and anomaly thresholds, and the model was chosen on window F1, which cannot see this.
Fix (T78), designed on the train and val splits only: take log(pos_weight) off the output bias and choose
the serving model from alerts on val. Both changes were made after this test result had been seen, so the
next lab numbers are a second look at the same 12 test sessions, not a first one.

### Lab evaluation (Stage 9), 2026-12-03 09:50 UTC

Held-out lab test split: 12 real sessions (10 faults, 2 healthy). Tick level through the real engine. A small sample: one session moves a rate by about 0.1.

| Metric | Threshold | Heuristic | GRU (simulation-trained) | GRU (lab fine-tuned) |
|---|---|---|---|---|
| F1 (tick) | 0.670 | 0.768 | 0.670 | 0.775 |
| Precision / recall | 1.000 / 0.504 | 1.000 / 0.624 | 1.000 / 0.504 | 1.000 / 0.632 |
| False-positive rate | 0.000 | 0.000 | 0.000 | 0.000 |
| ROC-AUC | 0.752 | 0.836 | 0.840 | 0.898 |
| Sessions missed | 4 | 3 | 4 | 3 |
| Fault-to-alert median (s) | 10 | 5 | 8 | 5 |
| Localisation Top-1 | 0.60 | 0.60 | 0.50 | 0.60 |
| Localisation Top-3 | 0.70 | 0.70 | 0.60 | 0.70 |
| Highest-risk baseline Top-1 | 0.60 | 0.60 | 0.30 | 0.50 |
| Window F1 | n/a | n/a | 0.710 | 0.808 |
| Conformal coverage (90% target) | n/a | n/a | 0.038 | 0.884 |
| Mean interval width | n/a | n/a | 0.001 | 0.080 |
| Diagnosis correct cause and node | 5/10 | 5/10 | 4/10 | 5/10 |
| Diagnosis fault type / node | 6 / 6 | 6 / 6 | 5 / 5 | 6 / 6 |
| Injection to audit p95 (s) | 25 | 25 | 35 | 25 |

Model used by the app for lab sources: lab fine-tuned GRU (chosen on the val split).

**Both lab runs above, 2026-12-03, are INVALID. Do not quote them.** After the laptop slept at 06:48 UTC the
simulated radio link stayed dead (the gNB refused the UEs' reconnection) while registration, PDU sessions
and latency probes still looked healthy. Sessions LAB-010 to LAB-045, 36 of 45, hold no user traffic, so
the models were trained, chosen and tested mostly on an idle network. The sessions were discarded on that
criterion alone (no traffic through the UPFs in the healthy lead-in, independent of any result) and are
being recorded again with the same plan and splits. The numbers stay here as a record.

### Lab evaluation (Stage 9), 2026-12-03 13:36 UTC

Held-out lab test split: 12 real sessions (10 faults, 2 healthy). Tick level through the real engine. A small sample: one session moves a rate by about 0.1.

| Metric | Threshold | Heuristic | GRU (simulation-trained) | GRU (lab fine-tuned) |
|---|---|---|---|---|
| F1 (tick) | 0.873 | 0.958 | 0.890 | 0.951 |
| Precision / recall | 0.952 / 0.806 | 1.000 / 0.919 | 0.981 / 0.815 | 0.967 / 0.935 |
| False-positive rate | 0.046 | 0.000 | 0.019 | 0.037 |
| ROC-AUC | 0.880 | 0.977 | 0.946 | 0.980 |
| Sessions missed | 1 | 0 | 1 | 0 |
| Fault-to-alert median (s) | 5 | 5 | 5 | 2 |
| Localisation Top-1 | 1.00 | 1.00 | 0.80 | 0.70 |
| Localisation Top-3 | 1.00 | 1.00 | 0.90 | 1.00 |
| Highest-risk baseline Top-1 | 1.00 | 1.00 | 0.40 | 1.00 |
| Window F1 | n/a | n/a | 0.883 | 0.953 |
| Conformal coverage (90% target) | n/a | n/a | 0.139 | 0.900 |
| Mean interval width | n/a | n/a | 0.001 | 0.000 |
| Diagnosis correct cause and node | 8/10 | 8/10 | 6/10 | 6/10 |
| Diagnosis fault type / node | 8 / 10 | 8 / 10 | 7 / 8 | 7 / 8 |
| Injection to audit p95 (s) | 30 | 30 | 35 | 30 |

Model used by the app for lab sources: lab fine-tuned GRU (chosen on the val split).

### 2026-12-03 audit corrections (no new measurements)

- UI update latency: the stored run in `results/performance.json` (measured 2026-12-02 21:47 UTC) is median 25.7 ms,
  p95 35.7 ms over 60 frames. The 33 / 38 ms in the Stage 7b entry above is an earlier run that the stored file no
  longer holds. Quote 25.7 / 35.7. `npm run e2e:latency` now writes that file only with `RECORD=1`.
- Lab evaluation of 13:36 UTC: the lab fine-tuned GRU's fault-to-alert median is 2.5 s (`results/lab_eval.json`);
  the table shows 2 because the script rounded to whole seconds. The script now prints one decimal.
- Forecast availability on the recorded lab sessions: gaps 2,115, of which 40 outside the T54 band (all about 3 s);
  24-sample sliding windows 1,125, blocked 680 (60%).
- Audit rerun of the live demo (real lab, UPF congestion 0.8): `upf_1` ranked first, action permitted and simulated,
  fault to alert 19.5 s, alert to audit 15.5 s (target 5 s missed; third run, after 6.4 s and 37 s).

## 2026-12-04: Stage 10 reasoner benchmark (held out, 40 incidents, ollama/qwen2.5:3b, CPU, 90 s budget)
- Correct cause and node: offline rules 36/40 (sim 30/30, lab 6/10); LLM full 30/40 (24/30, 6/10); without GraphRAG
  24/40; without topology 32/40; without causal edges 30/40.
- Cites the deciding metric: 37, 37, 36, 37, 36 of 40. Approved action: 37, 31, 26, 33, 31 of 40.
- Every LLM variant: catalogue-valid 40/40, schema valid 40/40, fallbacks 0/40. Median latency 29 / 16 / 26 / 22 s
  (full / no GraphRAG / no topology / no causal), p95 up to 47 s on lab cases.
- The model is below the rules; reported as measured (EVALUATION_REPORT 18). Run once, on 2026-12-03 and 04.
- Development cases only (seeds 7101 to 7120): 16/20 with the shipped prompt.

### Model evaluation (easy set), 2026-12-04 17:10 UTC (held-out test split, seeds 9001..9003, 183 scenarios, model `gru_v2-4cfb9b65`)

Tick-level detection through the real engine (hysteresis alerts). Simulator data only; not evidence for real networks.

| Metric | Threshold baseline | Heuristic (`heuristic_fallback`) | GRU (`temporal_gru`) | Target |
|---|---|---|---|---|
| F1 | 0.747 | 0.986 | 0.999 | >= 0.85 |
| Precision / recall | 1.000 / 0.596 | 0.998 / 0.974 | 1.000 / 0.997 | |
| False-positive rate | 0.000 | 0.005 | 0.001 | <= 0.05 |
| ROC-AUC (max node score) | 0.798 (binary) | 0.994 | 1.000 | >= 0.95 |
| Fault-to-alert median / p95 (s, sim time) | 5.000 / 80.000 | 5.000 / 10.000 | 0.000 / 5.000 | <= 5 |
| Scenarios missed | 58 | 0 | 0 | |
| Inference latency per window, median / p95 (ms, CPU) | 0.052 / 0.111 | 1.128 / 2.866 | 3.239 / 5.464 | reported |

GRU F1 minus the best baseline's F1: +0.013, FAIL (below the 0.03 the target requires). The heuristic is already near the ceiling on this easy set.

Per fault type (tick-level F1 / recall / FPR within that fault type's scenarios):

| Fault type | Threshold | Heuristic | GRU |
|---|---|---|---|
| congestion (36 scenarios) | 0.941 / 0.889 / 0.000 | 0.988 / 0.980 / 0.010 | 1.000 / 1.000 / 0.001 |
| cpu_overload (36 scenarios) | 0.420 / 0.266 / 0.000 | 0.981 / 0.962 / 0.000 | 0.995 / 0.992 / 0.002 |
| latency_spike (36 scenarios) | 0.754 / 0.605 / 0.000 | 0.990 / 0.983 / 0.007 | 1.000 / 1.000 / 0.001 |
| packet_loss (36 scenarios) | 0.997 / 0.993 / 0.000 | 0.991 / 0.981 / 0.000 | 0.999 / 0.998 / 0.000 |
| vnf_degradation (36 scenarios) | 0.326 / 0.195 / 0.000 | 0.979 / 0.964 / 0.011 | 0.998 / 0.996 / 0.000 |

Window level (GRU, no hysteresis, 145719 labelled test windows): precision 0.999, recall 0.999, F1 0.999, FPR 0.000, ROC-AUC 1.000. By fault type F1: congestion 1.000, cpu_overload 0.998, packet_loss 1.000, vnf_degradation 1.000, latency_spike 0.997.

Localisation with the GRU scorer (top-1 / top-3 / highest-risk baseline top-1): 1.000 / 1.000 / 0.900; with the heuristic: 1.000 / 1.000 / 0.872. Targets: top-1 >= 0.80, top-3 >= 0.95, beat the baseline.

Conformal calibration: 216821 calibration windows (target >= 1,000), 90% target, q = 0.00118, measured coverage on 145719 held-out test windows = 95.1% (target 87 to 93%: FAIL); by class: fault 97.5%, clean 94.5%; mean interval width 0.00137. The interval covers the 0/1 window label.

### Stage 8: easy and hard held-out sets, new `gru_v2-4cfb9b65` against old `gru_v1-e51f1fb3`, 2026-12-04 17:10 UTC

Easy: seeds 9001-9003, 183 scenarios. Hard: seeds 29001-29003, 183 scenarios (noise 2x/3x, missing bursts, drift, slow onsets, overlapping faults). Tick level through the real engine.

| Metric | Easy: threshold | Easy: heuristic | Easy: old GRU | Easy: new GRU | Hard: threshold | Hard: heuristic | Hard: old GRU | Hard: new GRU |
|---|---|---|---|---|---|---|---|---|
| F1 | 0.747 | 0.986 | 0.998 | 0.999 | 0.784 | 0.946 | 0.970 | 0.977 |
| Precision | 1.000 | 0.998 | 1.000 | 1.000 | 1.000 | 0.996 | 0.982 | 0.989 |
| Recall | 0.596 | 0.974 | 0.997 | 0.997 | 0.645 | 0.900 | 0.958 | 0.965 |
| False-positive rate | 0.000 | 0.005 | 0.000 | 0.001 | 0.001 | 0.009 | 0.044 | 0.027 |
| ROC-AUC | 0.798 | 0.994 | 0.999 | 1.000 | 0.822 | 0.974 | 0.979 | 0.989 |
| Fault-to-alert median (s) | 5.000 | 5.000 | 0.000 | 0.000 | 30.000 | 15.000 | 5.000 | 5.000 |
| Fault-to-alert p95 (s) | 80.000 | 10.000 | 5.000 | 5.000 | 165.000 | 60.000 | 40.000 | 35.000 |
| Scenarios missed | 58 | 0 | 0 | 0 | 20 | 3 | 0 | 0 |

New GRU margin over the best baseline: easy +0.013, hard +0.031 (target >= +0.03). Old GRU: easy +0.012, hard +0.024.

Localisation (top-1 / top-3 / highest-risk baseline top-1). Easy, new GRU engine: 1.000 / 1.000 / 0.900; heuristic engine: 1.000 / 1.000 / 0.872. Hard (270 faults), new GRU engine: 0.630 / 0.826 / 0.559; heuristic engine: 0.637 / 0.826 / 0.567; old GRU engine: 0.611 / 0.830 / 0.452.

Conformal coverage, easy: 95.1% of 145719 windows (fault 97.5%, clean 94.5%), mean width 0.0014. Target 87 to 93%: FAIL.
Conformal coverage, hard: 86.8% of 159268 windows (fault 88.0%, clean 86.2%), mean width 0.0015. Target 87 to 93%: FAIL.
Window F1 (no hysteresis): easy 0.999, hard 0.988.

### Lab evaluation (Stages 9 and 8), 2026-12-04 17:11 UTC

Held-out lab test split: 12 real sessions (10 faults, 2 healthy). Tick level through the real engine. A small sample: one session moves a rate by about 0.1.

| Metric | Threshold | Heuristic | GRU (simulation-trained) | GRU (lab fine-tuned) |
|---|---|---|---|---|
| F1 (tick) | 0.873 | 0.958 | 0.938 | 0.951 |
| Precision / recall | 0.952 / 0.806 | 1.000 / 0.919 | 0.958 / 0.919 | 0.959 / 0.944 |
| False-positive rate | 0.046 | 0.000 | 0.046 | 0.046 |
| ROC-AUC | 0.880 | 0.977 | 0.967 | 0.979 |
| Sessions missed | 1 | 0 | 0 | 0 |
| Fault-to-alert median (s) | 5.0 | 5.0 | 5.0 | 2.5 |
| Localisation Top-1 | 1.00 | 1.00 | 0.80 | 0.70 |
| Localisation Top-3 | 1.00 | 1.00 | 1.00 | 1.00 |
| Highest-risk baseline Top-1 | 1.00 | 1.00 | 0.90 | 1.00 |
| Window F1 | n/a | n/a | 0.940 | 0.946 |
| Conformal coverage (90% target) | n/a | n/a | 0.593 | 0.887 |
| Mean interval width | n/a | n/a | 0.002 | 0.001 |
| Diagnosis correct cause and node | 8/10 | 8/10 | 6/10 | 6/10 |
| Diagnosis fault type / node | 8 / 10 | 8 / 10 | 7 / 8 | 7 / 8 |
| First (provisional) record p95 (s) | 25 | 25 | 25 | 25 |
| Provisional diagnoses correct | 6/8 | 6/8 | 5/7 | 5/7 |
| Confirmed decision p95 (s) | 30 | 30 | 30 | 25 |

Model used by the app for lab sources: lab fine-tuned GRU (chosen on the val split).

### Stage 8 pass marks: before and after, 2026-12-04

"Before" is the state tagged `save-before-8` (model `gru_v1`, no hard set). "After" is `gru_v2` and `gru_lab-2b0d3251`.
Easy and lab test sets are unchanged; the hard set is new (T93). No test set or target was changed.

| Pass mark | Target | Before | After: easy | After: hard | Lab before | Lab after |
|---|---|---|---|---|---|---|
| F1, temporal GRU | >= 0.85 | 0.998 | 0.999 | 0.977 | 0.951 | 0.951 |
| ROC-AUC | >= 0.95 | 0.999 | 1.000 | 0.989 | 0.980 | 0.979 |
| False-positive rate | <= 5% | 0.05% | 0.09% | 2.68% | 3.7% | 4.6% |
| GRU minus best baseline F1 | >= +0.03 | +0.012 | **+0.013** | +0.031 | -0.007 | -0.007 |
| Localisation Top-1 / Top-3 | >= 0.80 / 0.95 | 1.000 / 1.000 | 1.00 / 1.00 | **0.63 / 0.83** | **0.70** / 1.00 | **0.70** / 1.00 |
| Coverage at 90% | 87 to 93% | 90.7% | **95.1%** | **86.8%** | 90.0% | 88.7% |
| Calibration windows | >= 1,000 | 102,969 | 216,821 | (same) | 1,819 | 1,819 |
| Time to breach within 60 s | >= 70% | 55% (17/31) | 88% (22/25), fresh seeds | **28% (9/32)** | not measured | not measured |
| Forecast MAE gain at +1/+3/+5 min | >= 10% each | +51.0/+36.9/+15.8% | +47.2/+30.9/**+5.8%** | +36.9/+26.8/**+4.2%** | not measured | not measured |
| Injection to audit p95: first record / decision | <= 15 s | 25 s (one record) | **20 s / 25 s** | **20 s / 30 s** | **30 s** (one record) | **25 s / 25 s** |
| Fault to alert median, GRU / heuristic | <= 5 s | 0 / 5 s | 0 / 5 s | 5 / **15 s** | 2.5 / 5 s | 2.5 / 5 s |
| Correct cause, offline rules | >= 0.80 | 30/30 | 30/30 | 30/30 | **6/10** | **6/10** |

Time to breach on the same Stage 4 seeds (9101-9103): old method 55% (17/31), new method 68% (21/31), still below
70%; PRB utilisation is 0 of 8 there. On the hard set the new method (28%) is **worse** than the old one (47%).
Abrupt faults: the forecast stays 0.8 to 2.4% worse than persistence. The new fits project a breach within 5 min
more often when none follows (168 against 110 of 15,451 windows).

## 2026-12-06: UI update latency re-measured after Stage 8

`$env:RECORD="1"; npm run e2e:latency`, 60 frames, headless Chromium on the build machine: median 16.6 ms, p95 25.9 ms,
max 27.2 ms (target 1 s). Earlier run (2026-12-02): median 25.7 ms, p95 35.7 ms. The cause of the difference was not
investigated. `results/benchmarks.json` was rebuilt; no other mark changed.

## 2026-12-07: reasoner benchmark re-run completed (Stage 8 lab model)

`run_diag_benchmark.py --model qwen2.5:3b` without `--fresh`: 28 missing rows, 200/200. Correct cause and node:
offline rules 36/40 (sim 30/30, lab 6/10); LLM full 29/40 (24/30, 5/10); without GraphRAG 26/40; without topology
33/40; without causal edges 31/40. 22 lab rows are from the interrupted run of 2026-12-05 (higher latencies).
