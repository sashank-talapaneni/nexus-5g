# Completion checklist (roadmap section 22)

Each item is **Done** only if it was verified (a test run, a command, a screenshot or a measured number).
Otherwise it is Partly, Not done or N/A with the reason. Verified on 2026-12-02 unless noted.

## Foundation

| Item | Status | Evidence |
|---|---|---|
| Course branch created and parent commit recorded | N/A | Greenfield build, no parent codebase (DECISIONS T0, T1). Work is on branch `stage-0b` |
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
| Open5GS/UERANSIM laboratory pathway verified | **Not done** | Adapter, mapping, recorded replay and failure path are tested (`test_stage6_open5gs.py`, `e2e:open5gs`), but no live lab was ever run (WSL not installed) and the recorded session is a generated placeholder. User-only steps: `docs/LAB_SETUP.md` |
| Source provenance and metric units documented | Done | `docs/OPEN5GS_METRICS.md`, T5, T6, metric availability table on Data sources, `test_stage5_llm_provenance.py::test_metric_availability_*` |

## Intelligence

| Item | Status | Evidence |
|---|---|---|
| Neural model loading and preprocessing verified | Done | `test_ml_core.py` (shape, scaler, mask, hash check, tamper, feature-order tests), `test_ml_live.py` |
| Heuristic fallback explicitly identified | Done | `test_ml_live.py::test_missing_model_checkpoint_falls_back_and_says_so`, failure row 4, badge on every score |
| Model evaluation and baseline comparison completed | Done (with a miss) | `results/model_eval.json`; GRU F1 0.998 vs heuristic 0.986 vs threshold 0.747; the +0.03 target is **failed** (+0.012), reported in EVALUATION_REPORT 3 |
| Conformal calibration tested | Done | `test_ml_core.py::test_conformal_*`, `test_shipped_calibration_meets_the_stage_targets`; coverage 90.7% on 145,719 windows; failure row 6 |
| Metric causal evidence integrated | Done | `test_ml_core.py::test_graph_edges_*`, `test_ml_live.py::test_metric_graph_endpoint`, Intelligence "Causal evidence" tab (labelled plausible relationship) |
| Proactive forecasting and SLA checks validated | Partly | `results/forecast_eval.json`: pass at +1/+3/+5 min (+51/+37/+16%), **time-to-breach fails** (55% vs 70%) |

## Diagnosis and decision

| Item | Status | Evidence |
|---|---|---|
| Topology localisation integrated | Done | Top-1/top-3 1.000 on 180 held-out scenarios vs baseline 0.872 (`results/benchmarks.json`); `test_localise.py` |
| Incident retrieval working | Done | `test_kb.py`; similar incidents on the Diagnosis page |
| GraphRAG context constructed correctly | Done | `test_providers.py::test_graph_context_is_compact_and_has_relationships`, `test_graph.py` |
| Structured LLM diagnosis and fallback tested | Partly | Validation, injection safety and fallback tested with injected transports (`test_providers.py`, `test_stage5_llm_provenance.py`, failure row 5). **No hosted LLM was ever called with a real key** |
| Safety constraints and rejection reasons tested | Done | `test_safety.py`, 40-case benchmark 40/40 (`test_bench.py`), Demo B "Blast radius 9 exceeds 4" (`e2e:lifecycle`) |
| Simulated remediation clearly labelled | Done | `ActionSimulation.simulated: Literal[True]`, `test_orchestrator.py::test_nothing_real_is_touched_simulated_flag_everywhere`, "Simulated" label in `docs/design/screenshots/stage3-diagnosis-permitted.png` |
| Incident audit records persisted | Done | `test_orchestrator.py` audit tests, Audit page, `e2e:lifecycle` (2 records, export ok) |

## Frontend and explainability

| Item | Status | Evidence |
|---|---|---|
| Six-section navigation working | Done | `app.test.tsx`, all e2e suites |
| 2D topology and 3D twin functional | Done | `stage5.test.tsx`, `e2e:follow` (real 3D canvas rendered), screenshots `stage5-topology-3d.png`, `stage5-topology-2d.png` |
| Diagnosis and remediation workflow visible | Done | `e2e:lifecycle`, `stage3-diagnosis-*.png` |
| Signal provenance and observatory retained | Done | `test_stage5_observatory.py`, provenance tests, `stage5-provenance.png`. Observatory has only been exercised with simulation vs upload and recorded placeholder, never real lab data |
| Validation and audit views integrated | Done | `stage7.test.tsx`, `npm run e2e:validation` (18 pass marks rendered from the real backend), `docs/design/screenshots/stage7-validation-offline.png` |
| Loading, empty and error states handled | Done | `DataState` tests in `app.test.tsx`, error test in `stage7.test.tsx`, per-page tests |

## Final verification

| Item | Status | Evidence |
|---|---|---|
| Unit and integration tests passing | Done | `python scripts/check.py` all PASS (see PROGRESS.md for the counts). GitHub CI has not been run (no push) |
| Failure scenarios tested | Done | `tests/test_stage7_failures.py`, 10/10 for the 10 rows of roadmap 16.2 |
| Benchmark results reproducible | Done | `run_benchmarks.py` run twice: identical apart from test timings; earlier audits re-ran `eval_model.py` with identical results (CPU timings differ) |
| Technical report and README complete | Done | `README.md`, `docs/EVALUATION_REPORT.md`, ARCHITECTURE, DATASET, MODEL, API, DEMO |
| End-to-end demonstration rehearsed | Partly | Demos A and B pass in a real browser (`e2e:lifecycle`, Demo A 2.5 s wall); Demo C only on recorded placeholder and the disconnected path; the clean-clone run (optional item 11) was not done |
| Original and course-specific contributions documented | Done | Greenfield (T0, T1): all code written for this course; NetOracle credited only as the originating concept |

## Part 4 pass marks not met or not measured

Failed: GRU advantage (+0.012 vs 0.03), time-to-breach (55% vs 70%), injection-to-audit p95 (25 s vs 15 s, T66).
Not measured: backend line coverage (no coverage tooling could be installed offline), UI update latency as an
offline number. Not run: optional ablations, system-performance profiling, clean-clone test.
