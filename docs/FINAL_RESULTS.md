# NEXUS-5G final results (2026-12-07)

Every number below comes from `results/*.json` (mainly `results/benchmarks.json`, `results/lab_eval.json`,
`results/diagnosis_llm.json`, `results/explain_llm.json`) or from `docs/CONFORMANCE.md`. Easy and hard are
held-out simulator seeds (9001-9003 and 29001-29003); lab is 12 held-out real Open5GS sessions. Nothing was tuned
on the test sets after it was read.

## 1. Results

| Area | Metric | Result (easy / hard / lab) | Pass mark | Met or missed |
|---|---|---|---|---|
| Detection | F1, temporal GRU | 0.999 / 0.977 / 0.951 | ≥ 0.85 | Met |
| Detection | ROC-AUC | 1.000 / 0.989 / 0.979 | ≥ 0.95 | Met |
| Detection | False-positive rate | 0.09% / 2.68% / 4.6% | ≤ 5% | Met |
| Detection | GRU F1 over the best baseline | +0.013 / +0.031 / −0.007 | ≥ +0.03 | Missed on easy and lab |
| Localisation | Top-1 / Top-3 | 1.00/1.00 / 0.63/0.83 / 0.70/1.00 | ≥ 0.80 / 0.95 | Missed on hard and lab |
| Localisation | Beats highest-risk baseline (Top-1) | 1.00 vs 0.90 / 0.63 vs 0.56 / 0.70 vs 1.00 | above baseline | Missed on lab |
| Uncertainty | Calibration windows | 216,821 (lab 1,819) | ≥ 1,000 | Met |
| Uncertainty | Coverage at 90% target | 95.1% / 86.8% / 88.7% | 87% to 93% | Missed on easy and hard |
| Diagnosis | Correct cause, offline rules | 30/30 / 30/30 / 6/10 | ≥ 0.80 | Missed on lab |
| Diagnosis | Action in catalogue, valid output | 100% / 100% / 7/10 | 100% | Missed on lab |
| Diagnosis | Correct cause, local LLM vs rules (40 held-out) | 29/40 vs 36/40 | none (comparison) | LLM worse than rules |
| Safety gate | Boundary cases | 40/40 (26 unsafe rejected, 14 safe accepted) | 100% | Met |
| Forecast | MAE gain vs persistence, +1 / +3 / +5 min | +47.2/+30.9/+5.8% / +36.9/+26.8/+4.2% | ≥ 10% at each | Missed at +5 min |
| Forecast | Time to breach within ±60 s | 88% (22/25) / 28% (9/32) | ≥ 70% | Met on fresh easy seeds only |
| Speed | Fault injection to alert, median GRU / heuristic | 0/5 s / 5/15 s / 2.5/5 s | ≤ 5 s | Missed on hard (heuristic) |
| Speed | Injection to audit p95, first record / decision | 20/25 s / 20/30 s / 25/25 s | ≤ 15 s | Missed |
| Speed | UI update after a frame | median 17 ms, p95 26 ms | ≤ 1,000 ms | Met |
| Engineering | Backend line coverage | safety 100.0%, ingestion 94.2%, scoring 94.1%, rest 95.7% | ≥ 90% / ≥ 70% | Met |
| Reliability | Failure scenarios of roadmap 16.2 | 10/10 | pass | Met |
| Explain | Rephrase with the real local model (`qwen2.5:3b`) | 2 of 3 accepted (17.7 s, 3.4 s); 1 rejected for a flipped meaning (1.9 s); injected changed figure rejected; injected hang fell back at 90.4 s | numbers unchanged or template kept | Met |
| Conformance | EL slides / roadmap / integration / honesty rows | 49 PASS 5 FAIL / 43 PASS / 11 PASS / 5 PASS | all PASS | 5 slide-12 labels not built |

## 2. Limitations

- The primary demo runs on simulated data, and every remediation is simulated. Nothing changes a real network.
- On the real lab, the simple heuristic detector beats the GRU (F1 0.958 against 0.951), and lab diagnosis is 6/10.
  The GRU is kept there because model choice used validation data only (T74, T78).
- Conformal coverage misses its band on easy and hard data. On the lab it covers 66.7% of fault windows, against
  88.7% overall. Coverage is an average, not a guarantee for one window.
- The local LLM is worse than the offline rules (29/40 against 36/40), and slower (median 27 s, p95 52 s). Its
  rephrases are accepted only when every number and meaning word survives.
- The safety gate checks the action, not whether the diagnosis is true: 2 of 10 lab cases were wrong and still
  permitted, for both reasoners.
- Forecasting extends trends. It cannot anticipate abrupt faults, and the hard-set time to breach is 28%.
- Decision latency (p95 25-30 s) misses the 15 s mark. The early record is provisional and never acted on.
- The live lab was last run on 2026-12-03 (`docs/evidence/lab_live_demo.json`). Later checks used the recorded
  real capture.

## 3. What was built and verified, by stage

Test counts are collected tests (`pytest --collect-only`, `vitest`) in the files for each stage on 2026-12-07.

| Stage | Built and verified | pytest | vitest | Other evidence |
|---|---|---|---|---|
| 0 Scaffold and contracts | Pydantic schemas, generated TS types, six routed pages, design tokens, CI | 31 | 21 | `check.py` "api types up to date" |
| 1 Data pipeline | Simulator (3 slices, 12 nodes, 5 faults, seed 42), SQLite, validation, WebSocket, reconnect recovery | 90 | 14 | `npm run e2e` (backend restart recovery) |
| 2 Detect and localise | Threshold baseline, heuristic scorer, alerts, topology store, localisation, 2D topology | 69 | 26 | `e2e` 2D and 3D screenshots |
| 3 Diagnose, gate, simulate, audit | Knowledge base, offline diagnosis, five-action catalogue, six-check gate, action simulator, audit trail | 130 | 17 | safety benchmark 40/40; `e2e:lifecycle` Demo A and B |
| 4 Real intelligence | GRU with attention, scaler and checkpoint, fallback, conformal calibration, metric graph, forecasting | 40 | 10 | `results/model_eval.json`, `results/forecast_eval.json` |
| 5 Twin, provenance, ingestion | Isometric 3D twin with 2D fallback, provenance trace, observatory, uploads, Data sources page | 62 | 30 | `e2e:follow` |
| 6 Open5GS | Prometheus adapter, recorded capture and replay, source health, honest labels | 18 | 3 | `e2e:open5gs` |
| 7 Prove and package | Failure scenarios, benchmarks, ablations, coverage, docs, demo package | 30 | 12 | `results/benchmarks.json`, `results/ablations.json`, clean clone `results/clean_clone.json` |
| 8 Hard set and provisional records | Hard held-out set (overlapping faults), early provisional diagnosis (T95) | 20 | 0 | hard columns in `results/benchmarks.json` |
| 9 Real lab | Open5GS + UERANSIM lab on WSL2, 45 recorded sessions, lab fine-tuned GRU, lab evaluation | 49 | 8 | `results/lab_eval.json`; live Demo A 2026-12-03 |
| 10 Causal, GraphRAG, local LLM | NOTEARS graph, incident knowledge graph retrieval, validated local LLM reasoner, reasoner benchmark | 42 | 7 | `results/diagnosis_llm.json`; `e2e:demo` |
| 11 Explain layer | 73-term glossary, live templates, (i) icons on six pages, optional rephrase (T101, T102) | 8 | 18 | `e2e:explain`; `e2e:explain-llm` (`results/explain_llm.json`) |
| **Total** | | **589** (587 passed, 1 skipped, 1 expected failure) | **166** | `check.py`: run 1 failed only the line-ending false check (fixed, T103); run 2 and the final run all PASS |

## 4. Not built / future work

1. **The five slide 12 labels** (T100, docs/CONFORMANCE.md section 5): faults "link failure", "interface failure",
   "configuration error"; "event and system logs" as data; actions "restart overloaded service" and "update
   configuration"; "action success probability" in the gate; "AMF overload" as a scored node. Replacement labels
   that match what is built are in `docs/SLIDE12_LABELS.md`.
2. **Hosted models were never called.** Only the local Ollama model was used. No hosted API (OpenAI, Anthropic and
   others) was benchmarked, and no key is in the repo.
3. **Live-lab re-run.** The lab numbers come from sessions recorded on 2026-12-03 and 2026-12-04. Re-running
   `scripts\lab\up.ps1`, `npm run e2e:lab` and `eval_lab.py` on the live lab after the final changes was not done
   (WSL was stopped).

## 5. How to run and demo

```powershell
python scripts/dev.py                         # backend :8000 + frontend :5173 (simulation, offline rules unless Ollama runs)
python scripts/check.py                       # ruff, pytest (300 s per test), API types, lint, vitest, build
cd frontend; npm run e2e; npm run e2e:lifecycle; npm run e2e:explain
powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1; npm run e2e:explain-llm   # optional, real local model
uv run --project backend python scripts/demo.py demo_a      # headless Demo A (demo_b for Demo B)
```

The 8-minute presenter script is `docs/DEMO.md`. Lab setup is `docs/LAB_SETUP.md`. Full evaluation detail is in
`docs/EVALUATION_REPORT.md`.
