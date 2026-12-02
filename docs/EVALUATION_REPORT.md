# Evaluation report

Everything here is measured on **seeded simulator data**. It shows that the system works on the simulator.
It is not evidence about real 5G networks, which are harder. Numbers come from `results/benchmarks.json`
(written by `scripts/run_benchmarks.py`), `results/model_eval.json` and `results/forecast_eval.json`; the
Validation and audit page shows the same file. Reproduce with the commands in the last section.

Measured results (Sections 3 to 8) are kept apart from simulated outcomes (Section 9): the "before and after"
numbers on the Diagnosis page come from assumed effect factors in `config/effects.yaml`, not from
measurement, and are not part of any benchmark.

## 1. Method and splits

- Scenario-level splits only (T23, T43): training seeds 101-103, validation 104, calibration 105-106,
  detection and localisation test seeds **9001-9003** (183 scenarios), forecast test seeds 9101-9103,
  diagnosis benchmark seeds 9101-9130. Development and tuning used seeds 1-8 and the scenario files only.
- Test environment: Windows 11, Python 3.11, CPU-only PyTorch 2.5.1, single machine; latency numbers are
  per window on that CPU and vary run to run.
- Detection is scored at tick level through the real alert engine (hysteresis), positive meaning a fault is
  active, with the ramp-down tail ignored.

## 2. Pass marks (DECISIONS.md Part 4)

| Area | Metric | Result | Target | Status |
|---|---|---|---|---|
| Detection | F1 (GRU) | 0.998 | >= 0.85 | pass |
| Detection | ROC-AUC / FPR (GRU) | 0.999 / 0.05% | >= 0.95 / <= 5% | pass |
| Detection | GRU vs best baseline | +0.012 F1 | >= +0.03 | **fail** |
| Localisation | Top-1 (GRU / heuristic engine) | 1.000 / 1.000 | >= 0.80 | pass |
| Localisation | Top-3; beats highest-risk baseline | 1.000; baseline top-1 0.872 | >= 0.95 | pass |
| Uncertainty | Calibration windows | 102,969 | >= 1,000 | pass |
| Uncertainty | Coverage at 90% | 90.7% on 145,719 windows | 87-93% | pass |
| Diagnosis | Correct cause, 30 held-out incidents | 30/30 | >= 0.80 | pass |
| Diagnosis | Action in catalogue, valid output | 100% | 100% | pass |
| Safety gate | Boundary cases | 40/40 (26 violating, 14 valid, all accepted) | 100% | pass |
| Forecast | MAE vs persistence +1/+3/+5 min | +51.0% / +36.9% / +15.8% | >= 10% | pass |
| Forecast | Time-to-breach within 60 s | 55% (17/31) | >= 70% | **fail** |
| Speed | Injection to alert, median | 0.0 s GRU, 5.0 s heuristic | <= 5 s | pass (heuristic has no margin) |
| Speed | Injection to audit record, p95 | 25 s (median 20 s) | <= 15 s | **fail** |
| Speed | UI update after a frame | not measured here | <= 1 s | not measured |
| Engineering | Golden-path test | passes | passes | pass |
| Engineering | Backend line coverage | not measured | >= 90% / >= 70% | not measured |
| Reliability | Failure scenarios of roadmap 16.2 | 10/10 tests pass | pass | pass |

## 3. Detection (roadmap 16.3)

Baselines: a threshold scorer (SLA breach rules) and the heuristic scorer (rolling baseline deviation, noisy-OR).

| Metric | Threshold | Heuristic | GRU |
|---|---|---|---|
| Precision / recall | 1.000 / 0.596 | 0.998 / 0.974 | 1.000 / 0.997 |
| F1 | 0.747 | 0.986 | 0.998 |
| ROC-AUC | 0.798 (binary) | 0.994 | 0.999 |
| False-positive rate | 0.000 | 0.005 | 0.0005 |
| Inference per window, median / p95 (ms) | 0.014 / 0.024 | 0.295 / 0.486 | 2.75 / 3.70 |
| Scenarios missed of 183 | 58 | 0 | 0 |

Per fault type F1 (threshold / heuristic / GRU): congestion 0.941 / 0.988 / 1.000; CPU overload 0.420 / 0.981 /
0.995; latency spike 0.754 / 0.990 / 1.000; packet loss 0.997 / 0.991 / 0.998; VNF degradation 0.326 / 0.979 /
0.999.

Reading: the GRU is the best detector, but the heuristic is already near the ceiling on this simulator, so the
GRU improves F1 by only 0.012, below the 0.03 required. The honest conclusion is that the GRU did not clearly
help detection here; its extra value is the calibrated interval and the model identity, not accuracy.

## 4. Localisation (roadmap 16.4)

Ground truth is the injected node. 180 fault scenarios, ranking read 4 ticks after the incident opens; 85 of
them make a downstream node look worse than the source.

| Subset | Method top-1 | Method top-3 | Highest-risk top-1 | Highest-risk top-3 |
|---|---|---|---|---|
| All (180) | 1.000 | 1.000 | 0.872 | 0.944 |
| Downstream looks worse (85) | 1.000 | 1.000 | 0.800 | 0.906 |

By source node type, baseline top-1: UPF 0.756, router 0.822, gNB 0.911, app 1.000 (method 1.000 everywhere).
With the GRU engine the baseline top-1 is 0.756. Perfect scores reflect deterministic propagation delays in the
simulator, not a general solution (published root-cause benchmarks on real data reach about 0.2-0.4 top-1).

## 5. Safety gate (roadmap 16.6)

40 cases run against the real gate and the shipped `config/safety.yaml`. A case is correct only when the set of
failed checks equals the expected set exactly.

| Constraint | Violating cases | Rejected for that reason |
|---|---|---|
| Confidence (0.0, 0.3, 0.5, 0.699) | 4 | 4/4 |
| Risk class (provider claims, medium-risk action) | 4 | 4/4 |
| Blast radius (router_1, router_3, gnb_1, gnb_2) | 4 | 4/4 |
| Downtime (migrate_workload x4, two tightened limits) | 6 | 6/6 |
| Uncertainty (width 0.31, 0.5, 0.9, 1.0) | 4 | 4/4 |
| Action valid (wrong action, unknown fault, failed validation) | 4 | 4/4 |
| Valid low-risk cases (12 catalogue cases, 2 exactly at a limit) | 14 | 14/14 accepted |

Limitation: the cases are written by the same author as the gate, so they test that the gate implements its
policy, not that the policy is right. The thresholds are assumptions (T10). Downtime violations with the real
config only arise from `migrate_workload`, which also fails the risk check; two cases tighten the limit to
isolate the downtime check and are labelled so.

## 6. Diagnosis (roadmap 16.5)

30 incidents (6 per fault type, distinct nodes, seed-derived severity and downstream gain) from seeds 9101-9130,
none used for tuning, none present in the 30-incident knowledge base (which is authored text, not run output).
Offline rules provider only; no hosted LLM was called (no key). Rubric per incident, one point each:
(1) diagnosed fault type and node equal the injected ones; (2) the evidence cites a telemetry measurement of the
metric that defines the fault; (3) the action is in the catalogue, valid for the fault, and output validation
passed. Confidence is not scored.

Result: cause 30/30, evidence 30/30, allowed action 30/30, full rubric 30/30. A deliberately lazy provider
(always "latency spike") scores below 50% in `test_rubric_can_fail_and_scores_a_lazy_answer_low`, so the rubric
can fail. Caveat: the rule thresholds were set from seed-42 development runs (T45), and the simulator's fault
signatures are distinct, so a perfect score is expected here and says little about real incidents.

Sensitivity run (not used for tuning): diagnosing 10 s after an incident opens instead of 15 s still scored
30/30 but p95 injection-to-audit was 20 s; 5 s reached 15 s but mislabelled 5 of 6 congestion cases (cause
accuracy 0.83). The 15 s dwell is kept (T66), so the 15 s end-to-end target is reported as failed.

## 7. Uncertainty

Split conformal on 102,969 calibration windows, 90% target, measured coverage 90.7% on 145,719 held-out windows
(fault windows 96.3%, clean 89.2%). The interval covers the 0/1 window label and is about 0.0005 wide because the
model is very sharp. Do not read it as a guarantee for real data. Confidence on a diagnosis is a heuristic and is
labelled "confidence, not calibrated".

## 8. Forecast (roadmap 16.7)

Damped linear trend against last-value persistence, error pooled over latency, packet loss and PRB, each divided
by its SLA limit. Controlled gradual degradations: +51.0% / +36.9% / +15.8% better at +1/+3/+5 min (pass). Abrupt
step faults: 0.8 to 2.4% worse than persistence (a trend cannot anticipate a step). Time to breach within 60 s:
55% (target 70%, fail); the estimate runs late when a ramp flattens near the limit. Detection AUC is not used as
forecast evidence. The system does not claim to predict future faults.

## 9. Simulated outcomes (not measurements)

Remediation outcomes (for example latency falling after `scale_capacity`) are produced by multiplying current
metrics by assumed factors in `config/effects.yaml`. They illustrate the workflow; they do not measure what the
action would do on a network, and every one is labelled "Simulated".

## 10. Failure scenarios (roadmap 16.2)

`backend/tests/test_stage7_failures.py`, one test per row: normal network, UPF congestion, CPU overload,
missing checkpoint, LLM unavailable, missing calibration labels, unsafe action, Open5GS disconnected, invalid
upload, browser reconnect. All pass.

## 11. Limitations

- Simulator data only; no real-network or Open5GS lab result is reported. The recorded Open5GS session is a
  generated placeholder; the live lab has not been run.
- Easy benchmarks: near-ceiling scores for the heuristic, GRU, localisation and diagnosis.
- Not measured: backend line coverage (no coverage tool could be installed offline), UI update latency,
  hosted-LLM diagnosis quality, and the optional ablations and system-performance runs (see COMPLETION.md).
- Three pass marks are missed and reported as failed: GRU advantage (+0.012 vs 0.03), time-to-breach (55% vs
  70%), injection-to-audit p95 (25 s vs 15 s).
- Safety thresholds are assumptions; the safety benchmark checks the implementation, not the policy.
- Claims follow T17: fault classification and risk score, calibrated interval, plausible relationship,
  simulated remediation. No future-fault prediction, causal proof or autonomous control is claimed.

## 12. Reproduce

```powershell
cd backend
uv run python ../scripts/make_dataset.py; uv run python ../scripts/train_model.py     # optional, checkpoint is committed
uv run python ../scripts/eval_model.py                                                  # detection, calibration (slow)
uv run python ../scripts/eval_forecast.py                                               # forecast
uv run python ../scripts/run_benchmarks.py --with-tests                                 # localisation, safety, diagnosis, writes results/benchmarks.json
```

`--with-detection` re-runs `eval_model.py` first. Seeds fix every scenario, so reruns reproduce the numbers
except CPU timings. Earlier audits re-ran `eval_model.py` and matched `docs/EVALUATION_LOG.md` exactly.
