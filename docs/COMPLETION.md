# Completion checklist (roadmap section 22)

Each item is **Done** only if it was verified (a test run, a command, a screenshot or a measured number).
Otherwise it is Partly, Not done or N/A with the reason. Verified on 2026-12-02 unless noted.
Conformance against the roadmap and the EL slides (2026-12-07): docs/CONFORMANCE.md.

## Foundation

| Item | Status | Evidence |
|---|---|---|
| Course branch created and parent commit recorded | N/A | Greenfield build, no parent codebase (DECISIONS T0, T1). Stage branches were merged; work is on `main` |
| Original baseline and dependencies documented | Partly | No original baseline exists (T0). Dependencies are pinned in `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package-lock.json`, README Requirements |
| Removed features retired without broken imports | Done | Never built (T18); `git grep` for Hopfield, bandit, debate, cloud export finds nothing (audit 2026-12-02); full suite imports cleanly |
| Shared schemas and API contracts frozen | Done | `backend/app/schemas/`, `backend/openapi.json`, `check.py` fails if generated TS types drift ("api types up to date" PASS) |

## Data and networking

| Item | Status | Evidence |
|---|---|---|
| Simulation and controlled fault injection working | Done | `tests/test_simulator.py`, `test_api_stream.py::test_inject_*`, `npm run e2e` |
| CSV/JSON telemetry and topology ingestion validated | Done | `tests/test_stage5_uploads.py` (25+ cases), failure row 9 in `test_stage7_failures.py` |
| SQLite storage and incident IDs consistent | Done | `test_ingest_storage.py`, `test_orchestrator.py::test_audit_survives_a_restart_and_is_append_only`, `e2e:follow` (INC-001 kept across pages) |
| WebSocket updates and reconnection tested | Done | `test_api_stream.py::test_reconnect_recovers_missed_frames_over_http`, failure row 10, `e2e` backend-restart recovery |
| Open5GS/UERANSIM laboratory pathway verified | Done | Scripted lab (`scripts/lab/`), registration and PDU sessions per slice (`docs/evidence/lab_registration.txt`), real capture replayed (`fixtures/open5gs_session.jsonl`), Demo A on the live lab (`npm run e2e:lab`, `docs/evidence/lab_live_demo.json`, `stage9-live-*.png`), 45 labelled sessions (`data/lab/`), `test_stage9_*.py` |
| Source provenance and metric units documented | Done | `docs/OPEN5GS_METRICS.md`, T5, T6, metric availability table on Data sources, `test_stage5_llm_provenance.py::test_metric_availability_*` |

## Intelligence

| Item | Status | Evidence |
|---|---|---|
| Neural model loading and preprocessing verified | Done | `test_ml_core.py` (shape, scaler, mask, hash check, tamper, feature-order tests), `test_ml_live.py` |
| Heuristic fallback explicitly identified | Done | `test_ml_live.py::test_missing_model_checkpoint_falls_back_and_says_so`, failure row 4, badge on every score |
| Model evaluation and baseline comparison completed | Done (with a miss) | `results/model_eval.json`; precision, recall, F1, ROC-AUC and false positives of threshold, heuristic and GRU on easy, hard and lab sets on the Offline tab (T98, 2026-12-07); easy GRU F1 0.999 vs heuristic 0.986; +0.03 target **failed** on easy (+0.013), met on hard (+0.031); EVALUATION_REPORT 3 |
| Conformal calibration tested | Done (with a miss) | `test_ml_core.py::test_conformal_*`; coverage **95.1% easy and 86.8% hard, outside 87-93%** (T96; the pass-mark test is a strict expected failure); lab 88.7%; failure row 6 |
| Metric causal evidence integrated | Done | Linear NOTEARS (T83): `test_stage10_notears.py` (exact recovery of a known graph), `GET /api/causal-graph`, Intelligence "Causal evidence" tab ("Plausible, not proven causal") |
| Proactive forecasting and SLA checks validated | Partly | `results/forecast_eval.json`: MAE gain +47/+31/+6% on fresh seeds (**+5 min missed**); time to breach 88% fresh, 68% Stage 4 seeds, **28% hard** (EVALUATION_REPORT 8) |

## Diagnosis and decision

| Item | Status | Evidence |
|---|---|---|
| Topology localisation integrated | Done | Top-1/top-3 1.000 on 180 held-out scenarios vs baseline 0.872 (`results/benchmarks.json`); `test_localise.py` |
| Incident retrieval working | Done | `test_kb.py`; similar incidents on the Diagnosis page |
| GraphRAG context constructed correctly | Done | Incident knowledge graph (T84): `test_stage10_graphrag.py`, `test_providers.py`, "Retrieved context" on Diagnosis |
| Structured LLM diagnosis and fallback tested | Done (local model) | `ollama/qwen2.5:3b` through the whole pipeline; `test_stage10_llm.py` (unreachable, timeout, malformed, off-catalogue, injection, non-blocking); held-out benchmark EVALUATION_REPORT 18: 29/40 causes, **below the offline rules (36/40)** (200/200 rows with the Stage 8 lab model, completed 2026-12-07; some latencies are from an interrupted run). Hosted Anthropic and OpenAI were never called (no key) |
| Safety constraints and rejection reasons tested | Done | `test_safety.py`, 40-case benchmark 40/40 (`test_bench.py`), Demo B "Blast radius 9 exceeds 4" (`e2e:lifecycle`) |
| Simulated remediation clearly labelled | Done | `ActionSimulation.simulated: Literal[True]`, `test_orchestrator.py::test_nothing_real_is_touched_simulated_flag_everywhere`, "Simulated" label in `docs/design/screenshots/stage3-diagnosis-permitted.png` |
| Incident audit records persisted | Done | `test_orchestrator.py` audit tests, Audit page, `e2e:lifecycle` (2 records, export ok) |

## Frontend and explainability

| Item | Status | Evidence |
|---|---|---|
| Six-section navigation working | Done | `app.test.tsx`, all e2e suites |
| 2D topology and 3D twin functional | Done | `stage5.test.tsx`, `e2e:follow` (real 3D canvas rendered), screenshots `stage5-topology-3d.png`, `stage5-topology-2d.png` |
| Diagnosis and remediation workflow visible | Done | `e2e:lifecycle`, `stage3-diagnosis-*.png` |
| Signal provenance and observatory retained | Done | `test_stage5_observatory.py`, provenance tests, `stage5-provenance.png`. Observatory compares the real lab with simulation (`stage9-live-sources-fault.png`) |
| Validation and audit views integrated | Done | `stage7.test.tsx`, `npm run e2e:validation` (19 pass marks rendered from the real backend: 15 pass, 4 fail; re-run 2026-12-07), `docs/design/screenshots/stage7-validation-offline.png` |
| Loading, empty and error states handled | Done | `DataState` tests in `app.test.tsx`, error test in `stage7.test.tsx`, per-page tests |

## Final verification

| Item | Status | Evidence |
|---|---|---|
| Unit and integration tests passing | Done | `python scripts/check.py` all PASS (see PROGRESS.md for the counts). GitHub CI passed on commit `7d0cd91` (run 47767783266, 2026-12-07), which was then `origin/main` and HEAD |
| Failure scenarios tested | Done | `tests/test_stage7_failures.py`, 10/10 for the 10 rows of roadmap 16.2 |
| Benchmark results reproducible | Done | `run_benchmarks.py` run twice: identical apart from test timings; earlier audits re-ran `eval_model.py` with identical results (CPU timings differ) |
| Technical report and README complete | Done | `README.md`, `docs/EVALUATION_REPORT.md`, ARCHITECTURE, DATASET, MODEL, API, DEMO |
| End-to-end demonstration rehearsed | Done (`e2e:demo` re-run 2026-12-07 after Stage 8) | With the local model, Demo A in the walkthrough was escalated on risk class (the model rated the action medium); with the offline rules it is permitted. Demos A and B pass in a real browser (`e2e:lifecycle`, `e2e:demo` walks the whole map story across six pages at 1280 and 1440). **Clean-clone test first passed 2026-12-03, last run in `results/clean_clone.json`** (`scripts/clean_clone_test.ps1`): fresh `git clone` of HEAD, README steps only, Demo A ended `scale_capacity` permitted and simulated with audit record AUD-0001. It failed twice first and the README or repo was fixed each time (npm blocked by PowerShell execution policy: README note added; `demo.py` crashed printing "≥" on a cp1252 pipe: fixed). Demo C (model stopped) is part of `e2e:demo`: the amber "LLM unavailable, showing Offline rules" banner and the labelled fallback (Stage 10) |
| Original and course-specific contributions documented | Done | Greenfield (T0, T1): all code written for this course; NetOracle credited only as the originating concept |

## Stage 7b evidence (2026-12-03)

| Item | Status | Evidence |
|---|---|---|
| Ablations (scorer, topology context, retrieved incidents, safety gate) | Done | `scripts/run_ablations.py`, `results/ablations.json`, EVALUATION_REPORT 11, Validation Ablations tab. Topology helps (30/30 vs 28/30); retrieval gives **no accuracy benefit** (30/30 both, only confidence changes); gate blocked 26/26 and 15/15 unsafe cases; GRU +0.013 F1 on easy |
| System performance, 7 runs, median and p95 | Done | `scripts/run_performance.py`, `results/performance.json`, EVALUATION_REPORT 12, Live monitoring tab |
| Backend line coverage | Done | pytest-cov: safety 100.0%, ingestion 94.2%, scoring 94.1%, rest 95.7% (579 tests), `results/coverage.json` |
| UI update latency | Done | `npm run e2e:latency`: median 16.6 ms, p95 25.9 ms over 60 frames (target 1 s) |
| Forecast per horizon, time to breach and abrupt caveat | Done | EVALUATION_REPORT 8, Offline tab card, Intelligence Forecast tab "Forecast accuracy" |
| Whole demo story and layout rules | Passed, re-run 2026-12-07 after Stage 8 with `qwen2.5:3b` (Demo A escalated on Risk class) | `npm run e2e:demo` (six routes, incident bar and source label on every page, new elements only on their page and tab, no overflow at 1280 and 1440, no console errors) |
| Upload message "1 node" | Done | `uploads.plural`, `test_upload_message_uses_singular_and_plural` |

## Part 4 pass marks not met or not measured (Stage 8, 2026-12-04; full table in EVALUATION_REPORT 2)

Failed (reported, not tuned):
- GRU advantage on easy (+0.013 vs 0.03) and on lab (-0.007); met on hard (+0.031).
- Coverage: 95.1% easy, 86.8% hard (87-93%). `gru_v1` had met it on easy (90.7%).
- Localisation on the hard set: Top-1 0.63, Top-3 0.83; on lab Top-1 0.70.
- Forecast: +5 min gain 5.8% on fresh seeds and 4.2% on hard; time to breach 28% on hard.
- Injection to audit p95: first record 20 s, decision 25 s (30 s on hard); target 15 s. Demo A alone: 15 s.
- Heuristic fault-to-alert median on hard: 15 s (5 s).

Not measured: hosted-LLM diagnosis quality (no key), forecast on lab data.
Stage 10 (EVALUATION_REPORT 18): the local model is below the offline rules (29/40 against 36/40; lab 5/10 against
6/10). Its lab latencies are partly from an interrupted run and are not a clean measurement.
Lab test split, model in use (EVALUATION_REPORT 17), also missed: GRU advantage over the heuristic, localisation
Top-1 0.70, highest-risk baseline not beaten, diagnosis 6/10, injection to audit 25 s; fault-window coverage 66.7%.
