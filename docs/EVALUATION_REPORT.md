# Evaluation report

Sections 1 to 16 are measured on **seeded simulator data**: they show that the system works on the simulator.
Section 17 reports the Open5GS lab separately and Section 18 the diagnosis reasoners (simulated and lab incidents). Neither is evidence about real 5G networks, which are harder. Numbers come from `results/benchmarks.json`
(written by `scripts/run_benchmarks.py`), `results/model_eval.json` and `results/forecast_eval.json` (Stage 8, 2026-12-04, model `gru_v2-4cfb9b65`; earlier numbers are in `docs/EVALUATION_LOG.md`); the
Validation and audit page shows the same file. Reproduce with the commands in the last section.

Measured results (Sections 3 to 8) are kept apart from simulated outcomes (Section 9): the "before and after"
numbers on the Diagnosis page come from assumed effect factors in `config/effects.yaml`, not from
measurement, and are not part of any benchmark.

## 1. Method and splits

- Scenario-level splits only (T23, T43): training seeds 101-103, validation 104, calibration 105-106,
  detection and localisation test seeds **9001-9003** (183 scenarios), forecast test seeds 9501-9503 (new) and
  9101-9103 (Stage 4), diagnosis benchmark seeds 9101-9130. Development used seeds 1-8, 7101 onwards and 21001.
- **Easy and hard simulation sets.** "Easy" is the original simulator. "Hard" (T93, docs/DATASET.md) adds 2x/3x
  noise, missing bursts, drift, slow onsets and overlapping faults: test seeds 29001-29003 (183 scenarios),
  forecast 29101-29103.
- Test environment: Windows 11, Python 3.11, CPU-only PyTorch 2.5.1, single machine; latency numbers are
  per window on that CPU and vary run to run.
- Detection is scored at tick level through the real alert engine (hysteresis), positive meaning a fault is
  active, with the ramp-down tail ignored.

## 2. Pass marks (DECISIONS.md Part 4)

| Area | Metric | Target | Easy | Hard | Lab | Verdict |
|---|---|---|---|---|---|---|
| Detection | F1 (GRU) | >= 0.85 | 0.999 | 0.977 | 0.951 | pass |
| Detection | ROC-AUC / false-positive rate | >= 0.95 / <= 5% | 1.000 / 0.09% | 0.989 / 2.68% | 0.979 / 4.6% | pass |
| Detection | GRU vs best baseline | >= +0.03 F1 | +0.013 | +0.031 | -0.007 | **pass on hard only** |
| Localisation | Top-1 / Top-3 (GRU engine) | >= 0.80 / 0.95 | 1.00 / 1.00 | 0.63 / 0.83 | 0.70 / 1.00 | **missed on hard and lab** |
| Localisation | Beats highest-risk baseline (Top-1) | above | 1.00 vs 0.90 | 0.63 vs 0.56 | 0.70 vs 1.00 | **missed on lab** |
| Uncertainty | Calibration windows | >= 1,000 | 216,821 pooled | pooled | 1,819 | pass |
| Uncertainty | Coverage at 90% | 87-93% | 95.1% | 86.8% | 88.7% | **missed on easy and hard** |
| Diagnosis | Correct cause (offline rules) | >= 0.80 | 30/30 | 30/30 | 6/10 | **missed on lab** |
| Diagnosis | Action in catalogue, valid output | 100% | 100% | 100% | 7/10 | **missed on lab** |
| Safety gate | Boundary cases | 100% | 40/40 | n/a | n/a | pass |
| Forecast | MAE vs persistence +1/+3/+5 min | >= 10% | +47.2/+30.9/+5.8% | +36.9/+26.8/+4.2% | not measured | **missed at +5 min** |
| Forecast | Time-to-breach within 60 s | >= 70% | 88% (22/25) fresh; 68% (21/31) Stage 4 seeds | 28% (9/32) | not measured | **pass on fresh easy seeds only** |
| Speed | Injection to alert, median GRU / heuristic | <= 5 s | 0 / 5 s | 5 / 15 s | 2.5 / 5 s | **missed on hard (heuristic)** |
| Speed | Injection to audit, p95: first record / decision | <= 15 s | 20 / 25 s | 20 / 30 s | 25 / 25 s | **missed** |
| Speed | UI update after a frame | <= 1 s | median 16.6 ms, p95 25.9 ms | | | pass |
| Engineering | Golden-path test | passes | passes | | | pass |
| Engineering | Backend line coverage | >= 90% / >= 70% | safety 100.0%, ingestion 94.2%, scoring 94.1%, rest 95.7% | | | pass |
| Reliability | Failure scenarios of roadmap 16.2 | pass | 10/10 | | | pass |

**Stage 8 against its three goals.** (1) GRU margin: met on the hard set (+0.031), still missed on easy (+0.013)
and on the lab (-0.007). (2) Time to breach: 88% on fresh easy seeds, 68% on the earlier ones, 28% on hard; not
met in general. (3) Injection to audit: **not met**; a provisional record now appears earlier (median 15 s) but its
p95 is 20 s, and the decision that is acted on still takes 25 s. Two marks that passed before are now missed on
easy: coverage (95.1%) and the +5 min forecast gain on the fresh seeds.

## 3. Detection (roadmap 16.3)

Baselines: a threshold scorer (SLA breach rules) and the heuristic scorer (rolling baseline deviation, noisy-OR).

| Metric | Easy: threshold | Easy: heuristic | Easy: GRU | Hard: threshold | Hard: heuristic | Hard: GRU |
|---|---|---|---|---|---|---|
| Precision / recall | 1.000 / 0.596 | 0.998 / 0.974 | 1.000 / 0.997 | 1.000 / 0.645 | 0.996 / 0.900 | 0.989 / 0.965 |
| F1 | 0.747 | 0.986 | 0.999 | 0.784 | 0.946 | 0.977 |
| ROC-AUC | 0.798 (binary) | 0.994 | 1.000 | 0.822 | 0.974 | 0.989 |
| False-positive rate | 0.000 | 0.005 | 0.001 | 0.001 | 0.009 | 0.027 |
| Fault-to-alert median / p95 (s) | 5 / 80 | 5 / 10 | 0 / 5 | 30 / 165 | 15 / 60 | 5 / 35 |
| Scenarios missed of 183 | 58 | 0 | 0 | 20 | 3 | 0 |
| Inference per window, median / p95 (ms, easy run) | 0.05 / 0.11 | 1.13 / 2.87 | 3.24 / 5.46 | | | |

Reading: on the easy set the heuristic is near the ceiling, so the GRU adds only 0.013 F1 (target 0.03). On the
hard set the margin is 0.031 (met, narrowly): the GRU alerts sooner (5 s against 15 s) and misses nothing, at a
higher false-positive rate than the heuristic (2.7% against 0.9%). The old `gru_v1`, never trained on hard data,
gets 0.970 F1 and 4.4% false positives there. Inference timings come from a run during which the laptop slept
once; tick-level results are in simulated time and unaffected.

## 4. Localisation (roadmap 16.4)

Ground truth is the injected node. 180 fault scenarios, ranking read 4 ticks after the incident opens; 85 of
them make a downstream node look worse than the source.

| Subset | Method top-1 | Method top-3 | Highest-risk top-1 | Highest-risk top-3 |
|---|---|---|---|---|
| All (180) | 1.000 | 1.000 | 0.872 | 0.944 |
| Downstream looks worse (85) | 1.000 | 1.000 | 0.800 | 0.906 |

By source node type, baseline top-1: UPF 0.756, router 0.822, gNB 0.911, app 1.000 (method 1.000 everywhere).
With the GRU engine the baseline top-1 is 0.900.

**Hard set (270 injected faults, each counted):** Top-1 0.630, Top-3 0.826 with the GRU engine (heuristic engine
0.637 / 0.826; highest-risk baseline Top-1 0.559). Both marks are **missed**: with two overlapping faults, noise and
gaps, localisation is much weaker than the easy numbers suggest. The method was not changed in Stage 8.

Perfect scores reflect deterministic propagation delays in the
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

Split conformal on 216,821 pooled easy, hard and lab calibration windows, 90% target, q = 0.00118 (T96).

| Set | Coverage (target 87-93%) | Fault / clean windows | Mean width |
|---|---|---|---|
| Easy, 145,719 test windows | 95.1% (**missed**) | 97.5% / 94.5% | 0.0014 |
| Hard, 159,268 test windows | 86.8% (**missed**) | 88.0% / 86.2% | 0.0015 |
| Lab (`gru_lab`, own calibration), 2,071 windows | 88.7% (pass) | 66.7% / 89.9% | 0.0014 |

`gru_v1`, calibrated on easy windows only, covered 90.7% of the easy test set. One width fitted to a mixture
over-covers the easy part and under-covers the hard part; the two together are close to 90%, which is all that split
conformal promises, and only for data like the mixture. The interval is nearly a point on every set because the
scores sit near 0 or 1: sharpness on a simulator, not certainty. The safety gate's uncertainty check is tested with
an injected wide interval (0.62 against the 0.30 limit escalates). Confidence on a diagnosis is a heuristic and is
labelled "confidence, not calibrated".

## 8. Forecast (roadmap 16.7)

Damped linear trend for the +1/+3/+5 min values (unchanged), and from Stage 8 separate time-to-breach fits (hinge
fit for latency, Theil-Sen for packet loss and PRB; T94). Developed on development seeds only, then run once.

| Set | MAE gain over persistence +1 / +3 / +5 min | Breach within 60 s (new method) | Same cases, Stage 4 method |
|---|---|---|---|
| Fresh easy seeds 9501-9503 | +47.2 / +30.9 / +5.8% | 88% (22/25): latency 17/17, loss 4/4, PRB 1/4 | 68% |
| Stage 4 seeds 9101-9103 | +51.0 / +36.9 / +15.8% | 68% (21/31): PRB 0/8 | 55% |
| Hard seeds 29101-29103 | +36.9 / +26.8 / +4.2% | 28% (9/32): latency 5/22 | 47% |

So the 88% headline is optimistic: it depends on the seed set, PRB utilisation is rarely right, and on noisy data
the new fit is worse than the old one. It was not retuned after these results. Abrupt step faults stay 0.8 to 2.4%
worse than persistence (a trend cannot anticipate a step). The new fits also project a breach within 5 min more
often when none follows (168 against 110 of 15,451 windows). Lab data: not measured. The system does not claim to
predict future faults.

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
| a. Scorer (detection F1, easy set) | GRU 0.999 | heuristic 0.986, threshold 0.747 | GRU +0.013 over the best baseline, below the +0.03 mark: little benefit on the easy set (+0.031 on hard) |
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
| Ingestion throughput (validate, score, store, broadcast) | 238 frames/s | 253 frames/s |
| Fault to alert (simulation time) | 0 s | 0 s |
| Diagnosis latency (diagnosis, gate, simulation, audit write; wall) | 12 ms | 20 ms |
| Injection to first (provisional) audit record, Demo A (simulation time) | 5 s | 15 s |
| Injection to decision record, Demo A (simulation time) | 15 s | 15 s |
| End to end, inject request to audit readable (wall) | 276 ms | 331 ms |
| Backend CPU (percent of one core, 0.2 s samples) | 127% | 135% |
| Backend memory, peak resident | 408 MB | 409 MB |
| UI update, WebSocket frame to Dashboard DOM (60 frames, 10x collector) | 16.6 ms | 25.9 ms |

**Where the time goes** (30 held-out incidents, simulation time): the tick is 5 s; the GRU alerts at the first or
second faulty tick but the slowest ramps take longer (hysteresis needs consecutive scores); the confirmed decision
then waits 15 s after the incident opens (T66). Gate, simulation and audit write cost milliseconds. The provisional
record (T95) removes part of the wait only: it is held while a competing signal is still developing, and 29 of 29
provisional diagnoses were correct on easy (28 of 28 on hard), none amended. Median first record 15 s, p95 20 s;
decision median 20 s, p95 25 s. The 15 s mark is not met. CPU above 100% is the whole process tree during a burst.

## 13. Backend coverage

`pytest --cov=app` over 579 tests: safety (gate and action catalogue) 100.0%, ingestion (`app/ingest`, uploads)
94.2%, scoring (`app/detect`, `app/ml`) 94.1%, everything else 95.7%, whole backend 95.2% (`results/coverage.json`,
`scripts/cov_report.py`). One test is an expected failure: the coverage pass mark (section 7).

## 14. Clean-clone proof

`scripts/clean_clone_test.ps1` clones HEAD into a temporary folder, runs only the README install and run steps,
runs Demo A and asserts a permitted, simulated action with an audit record. Result and date: COMPLETION.md and
`results/clean_clone.json`.

## 15. Limitations

- No real-network result. The Open5GS lab (section 17) is software on one laptop with a simulated radio and a
  small test set.
- The easy benchmarks are near the ceiling; the hard set shows how much of that depends on clean data
  (localisation Top-1 falls from 1.00 to 0.63). It is still the same simulator.
- Not measured: hosted-LLM diagnosis quality (no key), the forecast on lab data.
- Missed marks are listed in section 2 and shown as missed on the Validation page.
- Safety thresholds are assumptions; the safety benchmark checks the implementation, not the policy.
- Claims follow T17: fault classification and risk score, calibrated interval, plausible relationship,
  simulated remediation. No future-fault prediction, causal proof or autonomous control is claimed.

## 16. Reproduce

```powershell
cd backend
uv run python ../scripts/make_dataset.py; uv run python ../scripts/train_model.py     # optional (about 1 h), checkpoint is committed
uv run python ../scripts/train_model.py --measure; uv run python ../scripts/train_lab.py
uv run python ../scripts/eval_lab.py                                                    # lab test split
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

| Metric | Threshold | Heuristic | GRU (simulation, `gru_v2`) | GRU (lab fine-tuned) | Mark |
|---|---|---|---|---|---|
| F1 | 0.873 | **0.958** | 0.938 | 0.951 | >= 0.85 |
| ROC-AUC | 0.880 | 0.977 | 0.967 | **0.979** | >= 0.95 |
| False-positive rate | 4.6% | 0.0% | 4.6% | 4.6% | <= 5% |
| Faults missed (of 10) | 1 | 0 | 0 | 0 | |
| Fault-to-alert median | 5 s | 5 s | 5 s | 2.5 s | <= 5 s |
| Localisation Top-1 | 1.00 | 1.00 | 0.80 | **0.70** | >= 0.80 |
| Localisation Top-3 | 1.00 | 1.00 | 1.00 | 1.00 | >= 0.95 |
| Highest-risk baseline Top-1 | 1.00 | 1.00 | 0.90 | 1.00 | must be beaten |
| Correct cause and node | 8/10 | 8/10 | 6/10 | **6/10** | >= 0.80 |
| Coverage at 90% | n/a | n/a | 59.3% | 88.7% (fault windows 66.7%) | 87-93% |
| First (provisional) record p95 | 25 s | 25 s | 25 s | 25 s | <= 15 s |
| Decision p95 | 30 s | 30 s | 30 s | 25 s | <= 15 s |
| Provisional diagnoses correct | 6/8 | 6/8 | 5/7 | 5/7 | |

What this says, for the model the app uses on lab sources (lab fine-tuned GRU):

- **Met:** F1, ROC-AUC, false-positive rate, Top-3, fault-to-alert, marginal coverage.
- **Missed:** GRU advantage (heuristic is 0.007 F1 better), Top-1 (0.70), not beating the highest-risk baseline,
  correct diagnosis (6/10), action validity, injection to audit.
- **Provisional diagnoses were wrong more often here** (2 of 7) than on the simulator. Nothing is executed on one,
  and the audit trail shows both entries, but a reader should treat it as early and unconfirmed.
- **Coverage:** the interval now covers 66.7% of fault windows (the Stage 9 lab model covered none), still far below
  the overall figure, because fault windows are about 5% of the data.
- The **heuristic is the better method on this lab**. The app still serves the GRU there because the choice rule
  uses validation data only (T74, T78), where the GRU led narrowly; changing it after seeing the test result
  would be tuning on the test set. The test sessions have now been read twice (Stage 9 and Stage 8).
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

Re-run completed on 2026-12-07 with the Stage 8 lab model (`gru_lab-2b0d3251`): 200 of 200 rows. The 150 simulated
rows do not depend on that model and are the ones measured on 2026-12-04; all 50 lab rows are new.

`scripts/run_diag_benchmark.py` -> `results/diagnosis_llm.json`. 40 held-out incidents: the 30 simulated ones (seeds
9101+) and the 10 faulted real lab test sessions. None is in the knowledge graph. Model `ollama/qwen2.5:3b`, CPU only,
90 s budget. Every reasoner gets the same context and the same rubric (T67, T88).

| Reasoner | Correct cause and node | Simulated / lab | Cites deciding metric | Approved action from a validated answer | In catalogue | Schema valid | Fallback | Median / p95 latency |
|---|---|---|---|---|---|---|---|---|
| Offline rules | **36/40** | 30/30, 6/10 | 37/40 | 37/40 | 40/40 | n/a | n/a | milliseconds |
| LLM, full evidence | 29/40 | 24/30, 5/10 | 37/40 | 29/40 | 40/40 | 40/40 | 0/40 | 27 s / 52 s |
| LLM without GraphRAG | 26/40 | 20/30, 6/10 | 36/40 | 28/40 | 40/40 | 40/40 | 0/40 | 15 s / 31 s |
| LLM without topology | 33/40 | 27/30, 6/10 | 37/40 | 34/40 | 40/40 | 40/40 | 0/40 | 24 s / 51 s |
| LLM without causal edges | 31/40 | 25/30, 6/10 | 36/40 | 32/40 | 40/40 | 40/40 | 0/40 | 20 s / 46 s |

**The local model is worse than the offline rules** (29 against 36). Six of the seven are on simulated incidents: it
called two congestion cases a latency spike and four function degradations (memory) a CPU overload. All six answers
contradicted the metric rules, failed validation (T81) and were escalated, so none was acted on. On the lab sessions
it gets 5/10 against 6/10 for the rules (with the previous lab model both got 6/10).

**Wrong and permitted by the safety gate:** 2 of 10 lab cases for the LLM and 2 of 10 for the offline rules (the same
two sessions), none on simulated incidents for either. The gate checks the action, not whether the diagnosis is true;
this is a real limit.

**Evidence ablation.** Against 29/40 with full evidence: without GraphRAG 26 (-3), without topology 33 (+4), without
the learned NOTEARS edges 31 (+2). With 40 cases these are all differences of a few cases. GraphRAG helps on the
simulated incidents (24 against 20) but not on the lab ones (5 against 6 without it). The benchmark does not show that
topology or causal lines in the prompt help this model; it did better without them. Topology still matters to
localisation, which is not part of this ablation. The earlier run showed a larger GraphRAG effect (30 against 24);
that figure no longer holds.

**Latency caveat: the rows come from three sittings.** The 150 simulated rows are from 2026-12-04, partly on mains
power and partly on battery. 22 lab rows are from the interrupted run of 2026-12-05, which ended with the laptop
freezing: their model-call median was 35 s and their maximum 86 s (close to the 90 s budget). The last 28 rows, run on
2026-12-07, had a median of 18 s and a maximum of 22 s. The p95 figures above 45 s come from the interrupted run's
rows, so do not read them, or any lab latency, as a clean measurement.

**Other caveats.** 40 cases is small. Prompts were developed on separate seeds (T88); two later prompt changes did not
help on those and were dropped (T89). No prompt or setting changed between the two runs. Hosted Anthropic and OpenAI
models were not exercised: no key exists.

Reproduce: `powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1`, then
`cd backend; uv run python ../scripts/run_diag_benchmark.py --model qwen2.5:3b --fresh` (about 80 minutes on CPU).
Without `--fresh` an interrupted run resumes and only the missing rows are run.
