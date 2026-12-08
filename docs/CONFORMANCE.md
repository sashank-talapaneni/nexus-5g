# Conformance audit against the roadmap and the EL slides (2026-12-07)

Sources: `docs/NEXUS-5G-EL-slides.pdf` (slides 3-15) and `docs/NEXUS-5G-roadmap.pdf` (sections 1-23).
Method: every requirement was matched to something run in this session: `python scripts/check.py`, the Playwright
suites, a walkthrough on `scripts/dev.py` with screenshots compared to `docs/design/NEXUS-5G-screens.pdf` and the
addendum, and the stored `results/*.json`. Commit audited: `738e6b5` plus the fixes listed at the end.
WSL was stopped, so Demo A ran on the recorded real capture (`fixtures/open5gs_session.jsonl`, `e2e:open5gs`), not
on the live lab; the live lab run from Stage 9 is cited as earlier evidence and marked as such.

Run results are in "Runs" at the end; totals under "Totals".

## 1. EL slides

| Source | Requirement | Evidence | Result |
|---|---|---|---|
| Slide 3 | Monitor the network, detect faults with ML, explain probable root causes, recommend safe actions | Dashboard live telemetry; GRU `gru_v2` scoring; Diagnosis page; safety gate; `e2e`, `e2e:lifecycle` | PASS |
| Slide 3 | Calibrated uncertainty and safety checks stop unsafe fixes | Conformal interval on every GRU score; gate Uncertainty and five other checks; Demo B escalated | PASS |
| Slide 3, 15 | Detect -> Explain -> Recommend safe actions | Incident lifecycle `test_orchestrator.py` golden path; `e2e:follow` | PASS |
| Slide 5 | Symptoms: high CPU, packet loss, low throughput, high latency | All four are model features and evidence lines (`app/diagnosis/evidence.py`) | PASS |
| Slide 5 | One symptom, several causes; find where and why | Localisation separates detected node and ranked source (`test_localise.py`); Top-1 1.00 easy | PASS |
| Slide 5 | Suggest a fix only after checking it is safe | Every action passes the six-check gate before simulation (`test_safety.py`, 40/40 benchmark) | PASS |
| Slide 6 obj. 1 | One platform: monitor live, detect faults, record every incident | Six-page app, WebSocket stream, append-only audit store (`test_orchestrator.py::test_audit_survives_a_restart_and_is_append_only`) | PASS |
| Slide 6 obj. 2 | Deep learning detector on measurement trends, tested with precision, recall, F1, ROC-AUC | `CausalAttentionGRU` on 12x6 windows; `results/benchmarks.json` easy: P 1.000, R 0.997, F1 0.999, AUC 1.000; hard: P 0.989, R 0.965, F1 0.977, AUC 0.989; shown on Validation, Offline tab, card "Detection versus the threshold baseline" (added in this audit, T98) | PASS (was FAIL: precision and recall not in the UI) |
| Slide 6 obj. 3 | Explain why and where with causal analysis, topology and GraphRAG | NOTEARS graph (Intelligence, Causal evidence), topology localisation, GraphRAG context and evidence table (Diagnosis) | PASS |
| Slide 6 obj. 4 | Safe-fix engine checks every fix against rules and uncertainty | `app/diagnosis/safety.py`, six checks returned one by one; Uncertainty check uses the interval width | PASS |
| Slide 6 obj. 5 | Dashboard and 3D view; measure response time | Dashboard and isometric 3D twin (`e2e:follow` renders the canvas); `results/performance.json` (7 runs, end to end median 276 ms, diagnosis 12 ms); UI update median 16.6 ms (`e2e:latency`) | PASS |
| Slide 6 example | 12 readings form one window | `window.length: 12` in `config/scoring.yaml`; model input 12x6 (`test_ml_core.py`) | PASS |
| Slide 7 | Open5GS + UERANSIM lab on the laptop with real traffic | `scripts/lab/` (WSL2), `docs/evidence/lab_registration.txt` (registration and PDU sessions on 3 slices), iperf traffic; live Demo A on 2026-12-03 (`docs/evidence/lab_live_demo.json`). Not re-run today: WSL stopped | PASS (earlier evidence) |
| Slide 7 | Synthetic fault injection (congestion, CPU overload, packet loss, latency spikes) with where and when recorded | Simulator 5 faults, ground truth table (node, type, time, scenario id), `test_simulator.py`; lab faults `scripts/lab/faults.sh` with ground truth | PASS |
| Slide 7 | Prometheus records 6 KPIs: CPU, memory, latency, throughput, packet loss, PRB | `docs/OPEN5GS_METRICS.md`: all 12 nodes x 6 KPIs with quality labels; `app/ingest/open5gs.py`; `test_stage6_*`, `test_stage9_*` | PASS |
| Slide 7 | Clean, normalise, time-align | Ingestion validation (units T5, nulls with quality T6), training scaler applied at inference, windows sorted by time with gap detection (`detect/engine.py`, `max_gap_factor`) | PASS |
| Slide 7 | Sliding windows of the last 12 readings | As above | PASS |
| Slide 8 | GRU-based temporal attention model | `app/ml/model.py` two-layer GRU + multi-head temporal attention; attention strip on Intelligence, Provenance | PASS |
| Slide 8 | Fault-risk score | Sigmoid score on every node, shown with its mechanism badge | PASS |
| Slide 8 | Conformal calibration on held-out data; ambiguous cases separated; no aggressive action when evidence is weak | Split conformal on separate calibration windows (216,821); interval shown; gate Uncertainty check blocks wide intervals (`test_safety.py`). Coverage pass mark missed: 95.1% easy, 86.8% hard (target 87-93%), reported as missed | PASS (feature); pass mark missed, reported |
| Slide 9 | NOTEARS causal graph between KPIs, plausible not proven | Linear NOTEARS (T83), `test_stage10_notears.py` recovers a known graph; Intelligence tab labelled "Plausible, not proven causal" | PASS |
| Slide 9 | Topology graph of components and dependencies | SQLite property graph, 12 nodes; neighbourhood table on Topology; `test_graph.py` | PASS |
| Slide 9 | GraphRAG retrieves similar incidents and graph context | Incident knowledge graph (T84), `test_stage10_graphrag.py`; "Retrieved context · GraphRAG" card | PASS |
| Slide 9 | LLM combines evidence into a hypothesis (component, fault, evidence) | Local `ollama/qwen2.5:3b`, validated JSON, reasoner chip; `test_stage10_llm.py`; held-out 29/40 causes (offline rules 36/40, EVALUATION_REPORT 18) | PASS |
| Slide 4, 9 | Rule-based fallback | Offline rules provider, amber "LLM unavailable, showing Offline rules" banner (Demo C in `e2e:demo`) | PASS |
| Slide 10 | Suggest a fix (congestion -> reroute traffic) | Catalogue `config/effects.yaml`: congestion on UPF -> `reroute_slice` | PASS |
| Slide 10 | Gate checks confidence, uncertainty, risk, blast radius, downtime | Six checks incl. Action valid; per-check table on Diagnosis | PASS |
| Slide 10, 15 | All pass -> simulate; any fails -> reject and send to a human | `permitted` / `escalated` with human-review recommendation; Demo B "Blast radius 9 exceeds 4" (`e2e:lifecycle`) | PASS |
| Slide 10, 14 | Simulation only; never touch a real network; every decision in an audit log | `ActionSimulation.simulated: Literal[True]`, `test_nothing_real_is_touched_simulated_flag_everywhere`; no route writes Open5GS config; audit records | PASS |
| Slide 11 | PyTorch, FastAPI, SQLite, WebSocket, React, Three.js | `torch==2.5.1`, `fastapi==0.115.6`, SQLite + Alembic, `/ws`, React 18, `three` 0.169 + `@react-three/fiber` | PASS |
| Slide 11 | Dashboard shows health, faults, causes, affected parts, simulated fixes | Dashboard hero, slice cards, alerts, twin; Diagnosis outcome card "Simulated, not a real change" | PASS |
| Slide 11 | Detection metrics precision, recall, F1, ROC-AUC | See slide 6 obj. 2 (T98) | PASS (fixed) |
| Slide 11 | Correct-cause accuracy | Offline rules 30/30 easy, 30/30 hard, lab 6/10; LLM 29/40 (EVALUATION_REPORT 2, 18; Offline tab) | PASS |
| Slide 11 | Unsafe fixes rejected, safe fixes accepted | 26/26 unsafe rejected, 14/14 safe accepted (`results/benchmarks.json` safety; Offline tab tiles) | PASS |
| Slide 11 | Response time | Live monitoring tab: injection to alert, diagnosis, end to end, UI latency. Pass mark injection to audit p95 <= 15 s missed (20 s first record, 25 s decision), reported | PASS (measured); pass mark missed, reported |
| Slide 11 | Comparison with a threshold baseline | Threshold F1 0.747 vs GRU 0.999 easy, 0.784 vs 0.977 hard; lab 0.873 vs 0.951; Offline tab table (T98) and Ablations bars | PASS |
| Slide 12 fig. | Stages 1-6 of the figure (collection, preprocessing, GRU + attention, conformal band, causal + topology + GraphRAG + LLM, safety and remediation, dashboard, twin, incident explanation, performance vs baseline) | Covered by the rows above | PASS |
| Slide 12 fig. | Fault examples "Node overload" | CPU overload fault | PASS |
| Slide 12 fig. | Fault examples "Link failure", "Interface failure", "Configuration error" | Not built (T100). The built faults are the slide 7 text list plus VNF degradation | FAIL |
| Slide 12 fig. | "Event and system logs" collected | Not collected as data (T100). Lab registration state is read and shown on Data sources | FAIL |
| Slide 12 fig. | Candidate actions "Scale compute", "Reroute traffic" | `scale_capacity`, `reroute_slice` | PASS |
| Slide 12 fig. | Candidate actions "Restart overloaded service", "Update configuration" | Not built (T100; roadmap 13.2 fixes five actions) | FAIL |
| Slide 12 fig. | Gate inputs: confidence, uncertainty, blast radius, operational constraints | Confidence, Uncertainty, Blast radius, Downtime, Risk class, Action valid | PASS |
| Slide 12 fig. | Gate input "Action success probability" | Not built (T100); the simulator gives an estimated before/after, not a probability | FAIL |
| Slide 12 fig. | "Escalate for human review" / "Simulate and execute" | Escalate: yes. Execute: simulated only, by design (roadmap 13.5) | PASS |
| Slide 12 fig. | Example "AMF overload" | AMF is not a scored node in the roadmap 6.3 topology (T100) | FAIL |
| Slide 13 | Novelty: learned temporal detector, calibrated uncertainty, causal/topology graph, safety gate, simulation, audit trail, live telemetry | All present (rows above) | PASS |
| Slide 14 | Runs on a laptop | Whole suite and demo on this Windows laptop, CPU only | PASS |
| Slide 14 | Live monitoring and AI detection; clear explanation of cause and source node; fix suggestions that consider certainty; safe testing through simulation; dashboard, 3D view, full incident record | Rows above | PASS |
| Slide 14 | Shown with planned fault tests and comparison against a simple method | Held-out seeds 9001-9003 and hard 29001-29003; threshold and heuristic baselines | PASS |
| Slide 15 | Detect: deep model says how reliable each prediction is | Interval and calibration chip beside every GRU score | PASS |
| Slide 15 | Explain: metric links, network map and past incidents help an AI explain | Evidence table E1..En (telemetry, NOTEARS edge, incidents, topology) | PASS |
| Slide 15 | Safely respond: gate approves, rejects or sends to a human | Permitted, or escalated (rejected and sent to human review), as slide 10 defines | PASS |
| Slide 15 | Limitation: lab results with simulated fixes | README, EVALUATION_REPORT limitations; "Simulated" labels | PASS |

## 2. Roadmap

| Source | Requirement | Evidence | Result |
|---|---|---|---|
| 1.3 (1-15) | Telemetry, simulation, Open5GS, upload, temporal model + fallback, conformal, causal, topology, GraphRAG + LLM, forecasting, safety, simulated actions, provenance + observatory, React + 3D twin, audit + evaluation + demo | Each has a row below | PASS |
| 1.3, T18 | Hopfield, cloud export, contextual bandit, multi-round debate not built | `git grep` finds none | PASS |
| 1.4 | Ten success criteria (monitor, inject, identify, inspect, hypothesis, gate, simulated effects, retrieve history, no paid cloud, reproducible tests) | `e2e:follow` and `e2e:lifecycle` walk them; offline LLM and local model only; `check.py` | PASS |
| 2.4 | No claims of autonomous control, guaranteed causality, calibrated diagnosis confidence, real recovery | `git grep` of UI and docs: only negations ("not proof of cause", "not calibrated", "Not a guarantee") | PASS |
| 3, 3.1 | Seven layers, modular monolith (FastAPI, SQLite, PyTorch, React + Vite) | `docs/ARCHITECTURE.md`; one backend process | PASS |
| 3.2 | 16-step incident lifecycle as the integration contract | `test_orchestrator.py` golden path, `test_stage7_failures.py`, `e2e:lifecycle` | PASS |
| 4.1, Phase 0 | Parent branch, inventory, scope reduction | Greenfield (T0, T1): no parent code; nothing to remove; no imports of removed features | PASS (N/A by T0) |
| 4.3 | Shared schemas, units and provenance, mechanism label on every output, feature finished only when integrated | `backend/app/schemas/`, generated TS types checked in `check.py`; quality flags; mechanism badges | PASS |
| 6.1 | Canonical frame, 6 features, one unit convention | `schemas/telemetry.py`, fractions 0-1 (T5), `test_ingest_*` | PASS |
| 6.2 | Simulation (default), Open5GS, upload; validation; missing never invented | `.env.example` `DATA_SOURCE=simulation`; quality measured/derived/substituted/unavailable; `test_stage5_uploads.py` | PASS |
| 6.3 | Three slices of gNB, UPF, router, app; five faults with expected behaviour; ground truth | `config/topology.json`, `app/sim/`, ground truth table | PASS |
| 6.4 | SQLite with separate tables; stable incident ID linking everything | Alembic migrations; INC-nnn links prediction, context, diagnosis, decision, audit (`e2e:follow`) | PASS |
| 6.5 | Background loop, WebSocket, reconnect + HTTP reload | `test_reconnect_recovers_missed_frames_over_http`; `e2e` backend restart recovery | PASS |
| Phase 1 gate | Store, retrieve, stream; switching sources keeps schema; seeded runs reproduce | `test_simulator.py` determinism; `POST /api/sources/switch` tests | PASS |
| 7.2-7.3 | Lab sequence; per-metric source, query, unit, interval, direct/derived, availability | `scripts/lab/up.ps1`, `docs/OPEN5GS_METRICS.md`, metric availability table on Data sources | PASS |
| 7.4 | Lab down: offer simulation, visible change, never "live" on fallback | `e2e:open5gs` (down card, no frames, "Simulation, not live") | PASS |
| Phase 2 gate | Lab session, traffic, metrics visible in NEXUS-5G | Stage 9 live run (2026-12-03, `stage9-live-*.png`); recorded real capture today (`e2e:open5gs`) | PASS (live part is earlier evidence) |
| 8.1-8.2 | CausalAttentionGRU, seq 12, sigmoid; 7-step preprocessing with training scaler | `test_ml_core.py` (feature order, scaler hash, shape) | PASS |
| 8.3 | Reproducible split, baseline comparison, P/R/F1/AUC/FPR, no future-prediction claim | Scenario-level splits (docs/DATASET.md), EVALUATION_REPORT 3; GRU margin on easy +0.013 < +0.03 missed, reported | PASS (margin missed on easy, reported) |
| 8.4 | Fallback with mechanism label | `test_missing_model_checkpoint_falls_back_and_says_so` | PASS |
| Phase 3 gate | Inspectable score, model identity, inputs, alert; baseline comparison | Provenance tab (checkpoint id, 12x6 input); Offline tab | PASS |
| 9.1 | Separate calibration set, held-out coverage, 90% target, no "guaranteed", no update on missing labels | `test_conformal_*`; failure row 6 (`test_stage7_failures.py`) | PASS (coverage mark missed, reported) |
| 9.2-9.3 | Metric graph, artifact vs correlation distinction, cross-slice voting | NOTEARS with correlation comparison and slice votes on the Causal evidence tab | PASS |
| 9.4, Phase 4 gate | Risk + mechanism, interval, abnormal metrics, edges, limitations; invalid calibration shown | Intelligence tabs; "Calibration unavailable" chip when absent | PASS |
| 10.1-10.4, Phase 5 gate | Property graph, bounded neighbourhood, detected vs source, compact context, node selection, same highlight 2D/3D | `test_localise.py`, `test_graph.py`; Topology page; `e2e` 2D and 3D screenshots | PASS |
| 11.1-11.5, Phase 6 gate | KB with hashing retrieval, 6-step retrieval, single pass, validation, catalogue only, never executes, offline fallback | `test_kb.py`, `test_providers.py`, `test_stage10_llm.py` (malformed, off-catalogue, injection, timeout) | PASS |
| 12.1-12.4, Phase 7 gate | Trend extrapolation, outputs, real timestamps, SLA reference, error by horizon | Forecast tab; `results/forecast_eval.json`. Misses: +5 min gain 5.8% easy / 4.2% hard (target 10%), time to breach 28% hard (70%), reported | PASS (feature); marks missed, reported |
| 13.1-13.6, Phase 8 gate | Action vs safety split, five actions, six constraints with thresholds, per-check result, simulated before/after, audit, human review | `test_safety.py`, 40-case benchmark, `e2e:lifecycle` | PASS |
| 14.1-14.4, Phase 9 gate | Provenance chain, delta explanation, SHAP labelled as auxiliary, observatory with disclaimer | Provenance tab (7 steps, "Attention is not a full explanation", SHAP note); Observatory on Data sources | PASS |
| 15.1-15.7, Phase 10 gate | Six sections; required content per page; shared states; selected incident kept; labels | `app.test.tsx`, per-page tests, `e2e:follow`, `e2e:demo` | PASS |
| 16.1 | Unit tests over the ten listed services | 579 pytest | PASS |
| 16.2 | Ten integration scenarios | `test_stage7_failures.py` 10/10 | PASS |
| 16.3-16.7 | ML, localisation, diagnosis (rubric), safety (each violation and valid cases), forecast by horizon | `results/benchmarks.json`, EVALUATION_REPORT 3-8 | PASS (misses reported) |
| 16.8 | Throughput, fault to alert, diagnosis latency, end to end, WebSocket, CPU and memory, repeated runs | `results/performance.json` (7 runs), `e2e:latency` | PASS |
| 16.9 | Ablations: GRU vs heuristic, topology, retrieval, gate | `results/ablations.json`; retrieval gives no accuracy benefit, reported | PASS |
| Phase 11 gate | Suite passes; claims reproducible; measured vs simulated kept apart | `check.py` all PASS; `run_benchmarks.py` reproduces | PASS |
| 17.1-17.4, Phase 12 gate | Launcher steps, `.env.example`, no keys, seeded demo, offline demo, recorded backup; clone and reproduce | `scripts/dev.py`, `scripts/demo.py`; `results/clean_clone.json` (fresh clone of `7e02a2b` ran Demo A from the README) | PASS |
| 19 Demo A | Nine steps, UPF congestion, simulated | `e2e:lifecycle`, `e2e:follow`, `e2e:demo` | PASS |
| 19 Demo B | Blast radius over threshold rejected, reason, human review recorded | `e2e:lifecycle` "Blast radius 9 exceeds 4" | PASS |
| 19 Demo C | Lab integration, real measurements and their sources, kept apart from the synthetic incident | Recorded real capture (`e2e:open5gs`), Stage 9 live run | PASS (live part is earlier evidence) |
| 20 | Repo, README, architecture, technical report, evaluation report, dataset, model, API docs, demo package, presentation | README, docs/ARCHITECTURE, EVALUATION_REPORT, DATASET, MODEL, API, DEMO; slides in docs/ | PASS |
| 22 (35 items) | Completion checklist | `docs/COMPLETION.md`, each item with evidence; 2 items N/A by T0 (parent branch, original baseline) | PASS |
| 23 | Reproduce an incident, explain every decision, safe rejection, evidence | Demo A, provenance, Demo B, results files | PASS |

## 3. Integration (INTEGRATION_MAP.md and the addendum)

| Check | Evidence | Result |
|---|---|---|
| Exactly six routes, no new page | `App.tsx`: `/`, `topology`, `diagnosis`, `intelligence`, `sources`, `audit` (unknown paths show the Dashboard); `e2e:demo` counts them | PASS |
| Dashboard keeps hero, twin, slice cards, alerts, telemetry, healthy state; injection panel source-aware; "Real versus injected" only on live with ground truth | Screenshots; `stage9.test.tsx` | PASS |
| Dashboard hero tiles show the affected node (PDF page 1) | Fixed in this audit (T99), `stage2.test.tsx`, `e2e` | PASS (was FAIL) |
| Topology quality chip beside every metric | `stage9.test.tsx`; screenshot | PASS |
| Diagnosis: reasoner chip, schema chip, not-calibrated label, banner on LLM failure, GraphRAG card and evidence table, collapsed "How this diagnosis was produced" | `stage10.test.tsx`; `e2e:demo` | PASS |
| Intelligence: four tabs in order; NOTEARS view; easy/hard/lab coverage; forecast caveat; reasoner and NOTEARS in the trace | `stage10.test.tsx`, `stage4.test.tsx`; since T107 the Uncertainty tab shows the score, interval and calibration windows only (`stage4.test.tsx`, `stage9.test.tsx` assert the coverage rows are absent), and easy/hard/lab coverage is shown on Validation > Offline benchmarks in the "Empirical coverage at 90% target" row (`test_stage9_eval.py`, `e2e:validation`). Coverage by class and mean interval width are no longer on screen; they stay in `results/model_eval.json`, `results/benchmarks.json`, `results/lab_eval.json` and the `/api/model` response. This supersedes the Uncertainty line of `docs/design/INTEGRATION_MAP.md` | PASS (coverage moved to Validation, T107) |
| Data sources per addendum page 1 (four cards, lab card, availability, observatory, uploads, health, reasoner) | `stage9.test.tsx`; screenshot | PASS |
| Validation: four tabs; Offline per addendum page 5; Source and Reasoner columns; provisional and confirmed rows | `stage7.test.tsx`, `e2e:validation` | PASS |
| No stacked or floating panels; same components and tokens | `e2e:demo` layout checks; new card uses DenseCard and `.tbl` | PASS |
| Source and reasoner labels consistent on every page | `e2e:demo` checks header pill and incident bar on all six pages | PASS |
| Demo story A -> B -> C end to end in the UI | `e2e:demo` PASS (see Runs) | PASS |

## 4. Honesty

| Check | Evidence | Result |
|---|---|---|
| Source labels; simulation never "live" | `e2e:open5gs`, `stage6.test.tsx` | PASS |
| Mechanism label on every prediction | Badges on hero, bar, slices, alerts, neighbours, node panel | PASS |
| No invented numbers; UI numbers come from results files | Offline tab reads `/api/benchmarks`; pass-mark values above match `results/benchmarks.json` and EVALUATION_REPORT 2 | PASS |
| T17 wording | `git grep` (guarantee, autonomous, prove, future): negations only | PASS |
| Missed pass marks reported with true values | GRU margin easy +0.013; coverage 95.1% / 86.8%; hard Top-1 0.63 / Top-3 0.83; +5 min forecast 5.8% / 4.2%; time to breach hard 28%; injection to audit p95 20 s / 25 s; heuristic fault to alert hard 15 s. All shown as missed on the Offline tab | PASS |

## 5. What cannot be met as stated, and how to meet it

The five FAIL rows all come from the slide 12 schematic (T100). To build them:
1. Faults "link failure", "interface failure", "configuration error": add generators in `backend/app/sim/` (link down
   between two nodes; an interface's counters going to zero; a wrong QoS limit on a slice), the matching lab faults in
   `scripts/lab/faults.sh` (`ip link set down`, `tc` misconfiguration), new `FaultType` values, KB incidents in
   `config/incidents.json`, recommendations in `config/effects.yaml`; then `scripts/make_dataset.py`, `train_model.py`,
   `train_lab.py` and every evaluation (`eval_model.py`, `eval_lab.py`, `run_benchmarks.py`, `run_ablations.py`,
   `run_diag_benchmark.py`) with the same held-out seeds, and report the new numbers beside the old ones.
2. "Event and system logs": capture Open5GS and UERANSIM logs in `scripts/lab/capture.py`, store them as evidence lines
   linked to the incident (new table), and give them to the reasoner as delimited data.
3. Actions "restart overloaded service", "update configuration": add them to `ActionName` and `effects.yaml` with
   simulated effects and downtime; extend the 40-case safety benchmark.
4. "Action success probability": derive it from outcomes stored for past incidents with the same fault and action
   (needs an outcome field in the KB), show it as a seventh gate input, and re-run the safety benchmark.
5. "AMF overload": add AMF as a scored node in `config/topology.json`, the simulator and the lab exporter.

## Runs (2026-12-07, this laptop, one at a time)

| Run | Result |
|---|---|
| `python scripts/check.py` | All PASS: ruff, format, 579 pytest (1 skipped, 1 expected failure), API types, lint, vitest 147 (148 after the T99 test), build |
| `npm run e2e` | PASS: baseline 10.1 ms -> faulted 16.2 ms -> cleared; hero tiles switch to upf_1 and back to the mean |
| `npm run e2e:lifecycle` | First run FAIL (test race: audit table counted before a 4th record arrived; Demo A and B had passed). Test now waits for the table to catch up. Re-run PASS: Demo A permitted and simulated in 2.6 s, Demo B escalated "Blast radius 9 exceeds 4", 4 audit records |
| `npm run e2e:follow` | PASS: INC-001 followed across all pages, 3D rendered, bad uploads stored nothing, divergence 0.8829 |
| `npm run e2e:open5gs` | PASS: recorded real capture streamed, lab-down card, disconnect with fallback offer, simulation labelled not live |
| `npm run e2e:validation` | PASS: 19 pass marks rendered (15 pass, 4 fail) |
| `npm run e2e:latency` | PASS: median 17 ms, p95 26.4 ms over 60 frames (not recorded) |
| `npm run e2e:demo` | PASS with `ollama/qwen2.5:3b`: Demo A escalated on Risk class (model rated the action medium), Demo B escalated on blast radius, Demo C on the labelled offline fallback, Demo A repeated on the recorded real capture; 6 routes; 12 page and tab views at 1280 and 1440, no overflow |
| `npm run e2e:lab` | Not run: WSL stopped. Last PASS on the live lab 2026-12-03 |
| Screenshots | Offline tab, Dashboard incident and Diagnosis compared with screens PDF pages 1, 3, 6 and addendum pages 3, 5: same structure, components and labels |

## Totals

Slides: 49 PASS, 5 FAIL (all slide 12 schematic labels, T100). Roadmap: 43 PASS, 0 FAIL. Integration: 11 PASS.
Honesty: 5 PASS. Fixed in this audit: precision and recall in the UI (T98), hero tiles on the source node (T99),
lifecycle e2e race. Measured pass marks still missed are listed in section 4 with their true values.
