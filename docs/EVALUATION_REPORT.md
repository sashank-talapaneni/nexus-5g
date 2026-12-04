# Evaluation report

Sections 1 to 16 are measured on **seeded simulator data**: they show that the system works on the simulator.
Section 17 reports the Open5GS lab separately and Section 18 the diagnosis reasoners (simulated and lab incidents). Neither is evidence about real 5G networks, which are harder. Numbers come from `results/benchmarks.json`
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
| Speed | UI update after a frame (WebSocket frame to Dashboard DOM) | median 25.7 ms, p95 35.7 ms (60 frames) | <= 1 s | pass |
| Engineering | Golden-path test | passes | passes | pass |
| Engineering | Backend line coverage | safety 100.0%, ingestion 94.4%, scoring 95.4%, rest 97.1% (whole 96.3%) | >= 90% / >= 70% | pass |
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

## 11. Ablations (roadmap 16 and 17)

`scripts/run_ablations.py` writes `results/ablations.json` (Validation page, Ablations tab). Held-out data only:
the 30 diagnosis incidents of section 6 (seeds 9101-9130), detection seeds 9001-9003, the 40 safety cases and
15 Demo B style incidents (every fault type on each of the three shared routers, seeds 9301-9315). Nothing was
tuned on them. Reruns reproduce the same numbers (checked twice).

| Ablation | With | Without | Reading |
|---|---|---|---|
| a. Scorer (detection F1) | GRU 0.998 | heuristic 0.986, threshold 0.747 | GRU +0.012 over the best baseline, below the +0.03 mark: little benefit on this easy simulator |
| b. Topology (graph) context, correct cause and node | 30/30 | 28/30 | Helps: without localisation the node that first alerted is diagnosed, and on the 16 "downstream looks worse" incidents 14/16 are right instead of 16/16. Fault type is 30/30 either way |
| c. Retrieved similar incidents, correct cause | 30/30 | 30/30 | **No accuracy benefit.** Retrieval only feeds a confidence term (mean 0.91 with, 0.70 without), so without it the gate permits 4 of 30 diagnoses instead of 13: it changes how much the system is trusted, not whether it is right |
| d. Safety gate, unsafe actions that would run | 0 of 26 violating safety cases, 0 of 15 shared-router incidents | 26 of 26 and 15 of 15 | The gate blocked all of them (9 of the 15 on blast radius, the rest on other checks such as confidence) and wrongly blocked 0 of 14 valid cases |

Limits: "unsafe" in (d) means one of the gate's own six constraints fails, so it counts what the gate catches and
is not an independent harm measure. Ablations b and c remove information from the offline rules reasoner; they
say nothing about a hosted LLM, which was not run. Retrieval (c) might matter more with a weaker rule set.

## 12. System performance (roadmap 17)

`scripts/run_performance.py` (7 runs, median / p95) writes `results/performance.json`; the browser test
`npm run e2e:latency` adds the UI number. Machine: Windows 11 (10.0.26300), Intel 16 cores / 22 logical, 15.4 GB
RAM, Python 3.11.18, torch 2.5.1+cpu, FastAPI 0.115.6, scorer `temporal_gru`. The backend ran on a private port with
a temporary database and the clock stepped through `/api/sim/step` as fast as the machine allows, so wall times
are compute cost, not real-time delay.

| Measure | Median | p95 |
|---|---|---|
| Ingestion throughput (validate, score, store, broadcast) | 279 frames/s | 323 frames/s |
| Fault to alert (simulation time) | 0 s | 0 s |
| Diagnosis latency (diagnosis, gate, simulation, audit write; wall) | 10 ms | 19 ms |
| Injection to audit record, Demo A (simulation time) | 15 s | 15 s |
| End to end, inject request to audit readable (wall) | 220 ms | 390 ms |
| Backend CPU (percent of one core, 0.2 s samples) | 122% | 143% |
| Backend memory, peak resident | 388 MB | 400 MB |
| UI update, WebSocket frame to Dashboard DOM (60 frames, 10x collector) | 25.7 ms | 35.7 ms |

Fault-to-alert 0 s means the alert exists after the first faulty tick, matching the offline GRU evaluation. The
15 s injection-to-audit time is the fixed diagnosis dwell (T66); the 25 s p95 in section 2 comes from the 30
benchmark incidents, which include slower-ramping faults. CPU above 100% is the whole process tree during a burst.

## 13. Backend coverage

`uv add --dev pytest-cov` worked. `pytest --cov=app` over 457 tests: safety (gate and action catalogue) 100.0%,
ingestion (`app/ingest`, uploads) 94.4%, scoring (`app/detect`, `app/ml`) 95.4%, everything else 97.1%, whole
backend 96.3% (`results/coverage.json`, `scripts/cov_report.py`). The first run was scoring 80.6% because the
evaluation kit and dataset builder had no tests; `tests/test_stage7b_coverage.py` now checks their behaviour
(held-out split seeds are disjoint, label dead band, scenario coverage, checkpoint hash and tamper rejection).

## 14. Clean-clone proof

`scripts/clean_clone_test.ps1` clones HEAD into a temporary folder, runs only the README install and run steps,
runs Demo A and asserts a permitted, simulated action with an audit record. Result and date: COMPLETION.md and
`results/clean_clone.json`.

## 15. Limitations

- No real-network result. The Open5GS lab (section 17) is software on one laptop with a simulated radio and a
  small test set.
- Easy benchmarks: near-ceiling scores for the heuristic, GRU, localisation and diagnosis.
- Not measured: hosted-LLM diagnosis quality (no key) and a hard simulation set (marked "not run" on the
  Validation page).
- Three pass marks are missed and reported as failed: GRU advantage (+0.012 vs 0.03), time-to-breach (55% vs
  70%), injection-to-audit p95 (25 s vs 15 s).
- Safety thresholds are assumptions; the safety benchmark checks the implementation, not the policy.
- Claims follow T17: fault classification and risk score, calibrated interval, plausible relationship,
  simulated remediation. No future-fault prediction, causal proof or autonomous control is claimed.

## 16. Reproduce

```powershell
cd backend
uv run python ../scripts/make_dataset.py; uv run python ../scripts/train_model.py     # optional, checkpoint is committed
uv run python ../scripts/eval_model.py                                                  # detection, calibration (slow)
uv run python ../scripts/eval_forecast.py                                               # forecast
uv run python ../scripts/run_benchmarks.py --with-tests                                 # localisation, safety, diagnosis, writes results/benchmarks.json
uv run python ../scripts/run_ablations.py                                               # results/ablations.json
uv run --project . python ../scripts/run_performance.py                                 # results/performance.json (7 runs)
uv run pytest -q --cov=app --cov-report=json:../results/coverage_raw.json; uv run python ../scripts/cov_report.py
cd ..rontend; $env:RECORD="1"; npm run e2e:latency                                      # records UI update latency into performance.json
```

`--with-detection` re-runs `eval_model.py` first. Seeds fix every scenario, so reruns reproduce the numbers
except CPU timings. Earlier audits re-ran `eval_model.py` and matched `docs/EVALUATION_LOG.md` exactly.

## 17. Open5GS lab (Stage 9)

45 sessions recorded 2026-12-03 from the lab (docs/LAB_SETUP.md, docs/DATASET.md): 16 train, 6 val, 11
calibration, 12 test (10 faults, 2 healthy), fixed by seed before recording. Test results, tick level through the
real alert engine (`results/lab_eval.json`, `scripts/eval_lab.py`):

| Metric | Threshold | Heuristic | GRU (simulation) | GRU (lab fine-tuned) | Mark |
|---|---|---|---|---|---|
| F1 | 0.873 | **0.958** | 0.890 | 0.951 | >= 0.85 |
| ROC-AUC | 0.880 | 0.977 | 0.946 | **0.980** | >= 0.95 |
| False-positive rate | 4.6% | 0.0% | 1.9% | 3.7% | <= 5% |
| Faults missed (of 10) | 1 | 0 | 1 | 0 | |
| Fault-to-alert median | 5 s | 5 s | 5 s | 2.5 s | <= 5 s |
| Localisation Top-1 | 1.00 | 1.00 | 0.80 | **0.70** | >= 0.80 |
| Localisation Top-3 | 1.00 | 1.00 | 0.90 | 1.00 | >= 0.95 |
| Highest-risk baseline Top-1 | 1.00 | 1.00 | 0.40 | 1.00 | must be beaten |
| Correct cause and node | 8/10 | 8/10 | 6/10 | **6/10** | >= 0.80 |
| Action valid for the true fault | 8/10 | 8/10 | 7/10 | 7/10 | 100% |
| Coverage at 90% (all / fault windows) | n/a | n/a | 13.9% / 44.7% | 90.0% / **0%** | 87-93% |
| Injection to audit, p95 | 30 s | 30 s | 35 s | 30 s | <= 15 s |

What this says, for the model the app uses on lab sources (lab fine-tuned GRU):

- **Met:** F1, ROC-AUC, false-positive rate, Top-3, fault-to-alert, marginal coverage.
- **Missed:** GRU advantage (heuristic is 0.007 F1 better), Top-1 (0.70), not beating the highest-risk baseline,
  correct diagnosis (6/10), action validity, injection to audit.
- **Coverage is met only on average.** The calibrated interval never covers a fault window, because fault windows
  are 5% of the data and the conformal quantile is set by the healthy ones. Do not read it as an uncertainty
  estimate for faults.
- The **heuristic is the better method on this lab**. The app still serves the GRU there because the choice rule
  uses validation data only (T74, T78), where the GRU tied or led; changing it after seeing the test result
  would be tuning on the test set. A class-conditional calibration and a choice rule that includes the heuristic
  and localisation are the next improvements, to be judged on newly recorded test sessions.
- VNF degradation was diagnosed as congestion or latency spike in both test sessions, by every method.
- **Small sample:** one session moves a rate by 0.1.
- **The forecast is often unavailable on live lab data.** The T54 rule refuses any 24-sample window holding a gap
  under 3.3 s or over 7.5 s. 40 of 2,115 gaps in the 45 recorded sessions are about 3 s (the poll after a late
  one), which blocks 680 of 1,125 sliding windows (60%). The Forecast tab then says the intervals are irregular.

**History, kept in `docs/EVALUATION_LOG.md`.** Two earlier lab runs the same day are invalid: after a laptop sleep
the simulated radio link stayed dead while registration looked healthy, so 36 of 45 sessions held no user traffic.
They were discarded on that criterion alone and recorded again with the same plan (T79, T80). The prior correction
of T78 was added after the first of those invalid runs showed false alarms, so the test sessions are not entirely
unseen by the method's design.

**Live demonstration** (`docs/evidence/lab_live_demo.json`, two runs, UPF congestion at severity 0.8 injected from
the Dashboard): both ranked `upf_1` first, diagnosed UPF congestion and simulated `scale_capacity`. Fault to alert
was 6.4 s in one run and **37 s** in the other (target 5 s); alert to audit about 16-17 s in both. The latency rise
was visible within seconds in the second run, so the delay is the model's, not the lab's.

## 18. Diagnosis reasoners: offline rules and the local model (Stage 10, 2026-12-04)

`scripts/run_diag_benchmark.py` -> `results/diagnosis_llm.json`. 40 held-out incidents: the 30 simulated ones (seeds
9101+) and the 10 faulted real lab test sessions. None is in the knowledge graph. Model `ollama/qwen2.5:3b`, CPU only,
90 s budget. Every reasoner gets the same context and the same rubric (T67, T88).

| Reasoner | Correct cause and node | Simulated / lab | Cites deciding metric | Approved action from a validated answer | In catalogue | Schema valid | Fallback | Median / p95 latency |
|---|---|---|---|---|---|---|---|---|
| Offline rules | **36/40** | 30/30, 6/10 | 37/40 | 37/40 | 40/40 | n/a | n/a | milliseconds |
| LLM, full evidence | 30/40 | 24/30, 6/10 | 37/40 | 31/40 | 40/40 | 40/40 | 0/40 | 29 s / 44 s |
| LLM without GraphRAG | 24/40 | 20/30, 4/10 | 36/40 | 26/40 | 40/40 | 40/40 | 0/40 | 16 s / 31 s |
| LLM without topology | 32/40 | 27/30, 5/10 | 37/40 | 33/40 | 40/40 | 40/40 | 0/40 | 26 s / 33 s |
| LLM without causal edges | 30/40 | 25/30, 5/10 | 36/40 | 31/40 | 40/40 | 40/40 | 0/40 | 22 s / 40 s |

**The local model is worse than the offline rules** (30 against 36). The whole gap is on simulated incidents: it called
two congestion cases a latency spike and four function degradations (memory) a CPU overload. All six answers
contradicted the metric rules, failed validation (T81) and were escalated, so none was acted on. On the lab sessions
both get 6/10.

**Wrong and permitted by the safety gate:** LLM 3/10 lab cases, offline rules 2/10, none on simulated incidents for
either. The gate checks the action, not whether the diagnosis is true; this is a real limit.

**Evidence ablation.** Removing GraphRAG costs 6 correct causes (30 to 24), the only effect clearly larger than a few
cases. Removing topology (+2) or the learned NOTEARS edges (0) made no useful difference, so this benchmark does not
show that either helps the model. Topology still matters to localisation, which is not part of this ablation.

**Caveats.** 40 cases is small. Latency was measured partly on mains power and partly on battery (full-evidence median
26 s in the first 21 cases, 34 s in the last 19), with the machine otherwise idle. Prompts were developed on separate
seeds (T88); two later prompt changes did not help on those and were dropped (T89), so the held-out set was run once.
Hosted Anthropic and OpenAI models were not exercised: no key exists.

Reproduce: `powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1`, then
`cd backend; uv run python ../scripts/run_diag_benchmark.py --model qwen2.5:3b --fresh` (about 80 minutes on CPU).
