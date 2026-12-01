# NEXUS-5G progress

Build order is by vertical slice: a demo-able incident exists after Stage 3, and later stages upgrade components behind stable interfaces. A box is checked only when the stage gate is met (implemented, integrated, tested). Roadmap phase numbers are in brackets.

Current stage: Stage 1 (Stage 0 done)

| Stage | What gets built | Gate | Done |
|---|---|---|---|
| 0 Scaffold and contracts | Repo layout, backend + frontend skeletons, Pydantic schemas (telemetry, alert, incident, diagnosis, safety result, audit), generated TS types, design tokens, six shared components, six empty routed pages with top nav + incident bar, CI (lint + tests), `.env.example`, `scripts/dev.py` | One command starts both apps; UI shows the six pages in the final look; CI green | [x] |
| 1 Data pipeline [P1] | Simulator (3 slices, 12 nodes, 5 fault generators, seed 42, ground truth), SQLite storage, ingestion validation, WebSocket stream, reconnect recovery, live Dashboard with fault-injection controls | Normal and injected faults stored, retrieved and streamed; seeded runs reproduce exactly | [ ] |
| 2 Detect and localise [P3 baseline, P5] | Threshold baseline and heuristic scorer, alerts, topology store, localisation + neighbourhood, 2D topology page with node selection | Injected UPF congestion raises an alert and highlights `upf_1` and its neighbours; ID tests pass | [ ] |
| 3 Diagnose, gate, simulate, audit [P6 offline, P8, audit] | Incident KB (T24), retrieval, offline diagnosis, action catalogue, safety gate with per-constraint results, action simulator, audit records, Diagnosis page | **Demo A and Demo B work end to end** through the UI; unsafe action rejected with exact reason | [ ] |
| 4 Real intelligence [P3, P4, P7] | Train GRU, scaler + checkpoint metadata, model loading with fallback, conformal calibration, metric graph, explainability output, forecasting with SLA checks, Intelligence page | GRU meets the detection targets in DECISIONS.md Part 4 (or the shortfall is reported honestly); interval coverage measured; fallback labelled | [ ] |
| 5 Twin, provenance, ingestion [P9, P10, P1 upload] | Isometric 3D twin with 2D fallback, provenance trace, observatory, CSV/JSON + topology upload, Data sources page, optional hosted LLM provider (T19) | One incident followed dashboard to audit without losing context | [ ] |
| 6 Open5GS [P2] | Prometheus adapter, recorded-session capture and replay (T20), source health, honest labelling | Real or recorded lab metrics visible and correctly labelled | [ ] |
| 7 Prove and package [P11, P12] | Unit + integration + failure tests, benchmarks (ML, localisation, diagnosis, safety, forecast), ablations, README, API docs, model/dataset docs, evaluation report, demo package | Full suite passes; teammate can clone, run and reproduce Demo A from the README | [ ] |

## Session log
(Newest first. One line per session: date, what changed, tests status, next step.)
- 2026-12-02: Audit of Stage 0 (0A+0B): check.py all PASS (32 pytest, 23 vitest, ruff, build), dev.py starts both apps (health ok, frontend 200), six pages match the PDF at 1440 and 1280, no console errors, no keys, no forbidden claims. FAILED and fixed: Audit page showed invented benchmark and live-stat numbers as passed results; now "Not measured" (T35) plus a sample-values notice; .gitignore BOM removed. Stage 0 stays ticked. Next: /stage 1.
- 2026-12-02: Stage 0B done on branch stage-0b: Vite/React/TS/Tailwind shell, tokens, shared components, six pages + healthy dashboard + escalated diagnosis on typed mocks, generated API types with drift check (check.py and CI), Vitest 22 pass, Playwright screenshots in docs/design/screenshots/, dev.py starts both apps (verified: health ok, frontend 200). check.py all PASS (ruff, 32 pytest, gen:api, lint, vitest, build). Not verified: CI run on GitHub (no push). Static SVG twin; real 3D is Stage 5. Next: /stage 1.
- 2026-12-02: Audit of 0A: 32 pytest pass, ruff check+format clean, /api/health ok (data_source=simulation, llm=offline), openapi.json regenerates with no diff, no keys or removed features or forbidden claims found. No stage ticked, none to untick. Frontend (0B) absent, so UI gate not auditable. Next: /stage 0b.
- 2026-12-02: Stage 0A done on branch stage-0a: backend skeleton, Pydantic contracts, config, migrations, openapi.json, dev/check scripts, CI. 32 pytest pass, ruff clean, /api/health verified. Not done: CLAUDE.md autonomy-protocol edit (blocked by permission classifier). Next: /stage 0b. Stage 0 box stays unticked until 0B.
