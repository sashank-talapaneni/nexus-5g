# NEXUS-5G decisions log

Status: LOCKED. To change a locked decision, add a new entry that supersedes it; do not edit history.
Source of truth for scope: `NEXUS-5G Implementation Blueprint v1.0` (the roadmap PDF). This file records choices the roadmap left open.

**T0. Greenfield build.** There is no parent codebase and nothing is cloned. Wherever the roadmap says "existing", "retain" or names NetOracle files, read it as the intended behaviour and build it fresh from scratch. Roadmap Phase 0 (baseline audit, scope reduction) does not apply; it is replaced by Stage 0 in `docs/PROGRESS.md`. Do not copy code from NetOracle.

**T34. Stage 0B frontend choices.** (a) Tailwind v3 with the tokens as CSS variables; shared look (glass, dense, chips, tables) lives as component classes in `src/styles/index.css` so pages match the design source exactly. (b) Charts in Stage 0B are hand-drawn SVG to match the PDF; Recharts (T4) is introduced when live data arrives in Stage 1. (c) TypeScript pinned to 5.6 because openapi-typescript 7 crashes on TypeScript 7. (d) Selected incident: `?incident=` is the source of truth, mirrored in Zustand; nav links carry it. Mock incidents INC-001 (permitted) and INC-000 (escalated) cover both Diagnosis states. (e) Evidence strings use a `text|Source` convention until Stage 3 adds a typed source field to `Diagnosis`. | Keeps Stage 0B small and faithful to the PDF while staying behind the generated contract |

**T35. No unmeasured numbers in the UI.** Until a benchmark or live source exists, the Audit page shows "n/a / Not measured" with the Part 4 target, and the layout carries a "sample values" notice while pages run on Stage 0 mocks. | Audit of Stage 0 found invented F1, coverage and latency figures presented as passed results (violates the honesty rules)

---

## Part 1. UI and design (locked)

Pixel reference: `docs/design/NEXUS-5G-screens.pdf` (all six pages; see 1.9). It was derived from an "aurora glass" visual style with ops-console structure.
Direction: **"Aurora glass"** look with **ops-console structure** underneath.

### 1.1 Layout and navigation
| Item | Decision |
|---|---|
| Navigation | Top pill bar with exactly six sections: Dashboard, Topology and twin, Diagnosis, Intelligence, Data sources, Validation and audit |
| Persistent incident bar | Under the header on every page while an incident is selected: dot, incident ID (mono), fault title, risk chip, source label, elapsed time. Selected incident survives navigation (stored in URL `?incident=INC-001` and in app state) |
| Source label | Always visible in the header: "Simulation data", "Open5GS live", "Open5GS recorded session" or "Uploaded data". Fallback to simulation turns the label amber and shows a toast |
| Page width | Fluid, content max-width 1440px, 32px side padding. Must stay usable at 1280px wide; below 1024px show a "best on a laptop or larger" notice instead of a broken layout |
| Section order and URLs | `/` dashboard, `/topology`, `/diagnosis`, `/intelligence`, `/sources`, `/audit` |

### 1.2 Visual tokens (implement once as CSS variables, Tailwind reads them)
| Token | Value |
|---|---|
| `--bg` | `#0c0a1d` with three blurred radial blobs: violet top-left, rose right, sky bottom-center |
| `--text` / `--text-2` / `--text-3` | `#f1efff` / `#cfc9f5` / `#b6b1d9` (all pass 4.5:1 on `--bg`) |
| `--accent` | `#8b5cf6` (UI), `#a78bfa` (strokes, bars) |
| Status: nominal node | violet `#c4b5fd` (3D top face), badge text teal `#5eead4` for "healthy" and passed checks |
| Status: warning | amber `#fcd34d` |
| Status: fault | rose `#fb7185` (3D: `#e11d48`, `#9f1239` shaded faces) |
| Glass card (hero cards only) | `rgba(255,255,255,.06)` fill, `1px rgba(255,255,255,.12)` border, `backdrop-filter: blur(18px)`, radius 24px |
| Dense card (tables, charts, audit) | `rgba(26,22,56,.72)` solid-translucent fill, same border, **no blur**, radius 16px, 16px padding |
| Fonts | Sora (UI and numbers), JetBrains Mono (incident IDs, node IDs, table numerals) |
| Type scale | Hero number 104px/700, page title 44px/500, card title 15px/500, body 13-14px, minimum 11px |
| Gradient text | Allowed on the hero risk number only |

Rules: blur on at most 3 elements per screen (performance on student laptops while the 3D twin runs). Status never relies on color alone: always add an icon or word ("Escalated", "Fault").

### 1.3 Motion (ambient and purposeful)
- Flowing dashed links on active edges (red when on the fault path).
- Pulsing glow under a faulted node; faulted cube floats slightly.
- Numbers and charts ease between updates (300ms).
- Nothing else animates. No page-transition animations.
- `prefers-reduced-motion` disables all of it; a Settings toggle "Reduce motion" does the same.

### 1.4 Digital twin
- Three.js, **orthographic camera at fixed isometric angle**, flat-shaded `BoxGeometry` nodes (three face tones as in the prototype), animated link lines.
- Click selects a node (syncs with the 2D topology and the incident bar); hover shows a label. Scroll zoom limited to 0.6x-1.6x; drag pans. **No free orbit.**
- Build with `three` + `@react-three/fiber` + `@react-three/drei` (T4). No other 3D libraries.
- **Fallback:** if WebGL fails to initialise or the frame rate stays under 20 fps for 3 seconds, auto-switch to the 2D SVG topology and show "3D unavailable, showing 2D view". The 2D view is a first-class page, so the demo never depends on WebGL.

### 1.5 Data-heavy pages
Dense cards (see tokens), 12-13px type, mono numerals, sticky table headers. Every chart shows its unit and data source in the card subtitle.

### 1.6 Labels that must always be visible (from the roadmap)
"Simulated" on all remediation outcomes. The scoring mechanism badge (`temporal_gru`, `mlp_checkpoint`, `heuristic_fallback`) beside every risk score. "Estimate" on forecasts. "LLM" vs "Offline rules" on every diagnosis. "Calibration unavailable" instead of hiding the interval.

### 1.7 States
Every data component implements loading (skeleton shimmer), empty (one sentence + one action), error (what happened + retry), and disconnected (banner "Reconnecting..." with auto-retry, then reload state over HTTP).

### 1.8 Copy style
Sentence case everywhere. No exclamation marks. Buttons start with a verb. Errors say what happened and what to do.

### 1.9 Page layouts (locked)
The pixel reference is `docs/design/NEXUS-5G-screens.pdf` (source: `docs/design/screens-source.html`, one page per tab, 1440 wide). Build each page to match it. All numbers in the PDF are sample values. Rules that the PDF encodes:

| Page | Contents and decisions |
|---|---|
| Dashboard `/` | Hero (incident title, big risk number, interval, mechanism, three metric tiles) + isometric twin of the affected slice; three slice cards with sparkline; fault-injection panel (simulation mode only: fault type, node, severity, Inject / Clear, seed shown); recent alerts table; live telemetry chart with units and source in the subtitle |
| Topology and twin `/topology` | Full 12-node isometric twin with nominal / warning / fault legend, 3D isometric and 2D graph toggle, status row; right node-detail panel (6 metrics with quality, mechanism + risk, active incident link, investigation history); dependency neighbourhood table (component, type, risk, relationship); "why this node" explanation |
| Diagnosis `/diagnosis` | The central screen. Left: root cause with "LLM" or "Offline rules" label and "confidence, not calibrated" label, evidence table with source tags, three similar incidents with match %, compact graph context, output-validation checklist. Right: candidate action, safety gate table (check, value, limit, result for all six constraints), estimated outcome before/after labelled simulated, "if a check fails" explainer, buttons Open audit record / Export evidence. Failed state replaces the green "Permitted" chip with amber "Escalated to human review", names the failing check and hides the outcome card |
| Intelligence `/intelligence` | Four tabs (Uncertainty, Causal evidence, Forecast, Provenance), one visible at a time in the app. Uncertainty: interval bar, calibration windows, measured coverage. Causal: metric chain with edge strengths, labelled "plausible relationship". Forecast: history + dashed projection vs SLA line, time to breach, method label. Provenance: 7-step trace, checkpoint identity, attention strip with disclaimer, and the **metric-change explanation** table (baseline vs now vs change vs linked evidence) |
| Data sources `/sources` | Four source cards (Simulation, Open5GS live, Open5GS recorded, Uploaded) with status; telemetry and topology upload drop zones; source health; metric availability table (source or derivation, unit, quality chip); **Observatory** card (active vs shadow distribution, divergence score, disclaimer) lives here |
| Validation and audit `/audit` | Two tabs: Offline benchmarks, Live monitoring. Offline: eight pass-mark cards (target shown, from Part 4), ablation bars, safety-gate benchmark table. Live monitoring tab: ingestion rate, fault-to-alert latency, WebSocket clients, CPU and memory of the app, never mixed with offline numbers. Both tabs share the incident history and decisions table (incident, time, fault, node, mechanism, diagnosis label, decision, reason) with filter and Export JSON |

Where the PDF and this table disagree, the PDF wins for layout and this table wins for behaviour.

---

## Part 2. Technical decisions (take best call, rationale included)

| ID | Decision | Why |
|---|---|---|
| T1 | **Repo:** new repository `nexus-5g`, `main` protected by habit (work on short-lived feature branches, merge when tests pass). Layout: `backend/`, `frontend/`, `scenarios/`, `fixtures/`, `config/`, `docs/`, `scripts/`. The report credits NetOracle only as the originating concept, with all code newly written | Clean history; the contribution is unambiguously the student's |
| T2 | **Backend:** keep FastAPI modular monolith + SQLite + PyTorch. Python 3.11. `pydantic` v2 models in `app/schemas/` are the **single API contract** | Roadmap 3.1. Pydantic gives validation and OpenAPI for free |
| T3 | **Frontend types are generated** from the backend OpenAPI schema (`openapi-typescript`) in CI-checked step `npm run gen:api` | Enforces the roadmap rule that the UI never assumes fields the backend does not return |
| T4 | **Frontend stack:** React 18 + Vite + TypeScript (strict). Tailwind CSS reading the tokens above; React Router; TanStack Query for server data; Zustand for UI state (selected incident, reduce-motion); Recharts for charts; `three` + `@react-three/fiber` + `@react-three/drei` for the twin. No component kit; build the six shared components ourselves (GlassCard, DenseCard, StatusBadge, MetricTile, IncidentBar, DataState) | Mainstream, well-documented libraries that Claude Code writes reliably. TypeScript catches contract drift at build time |
| T22 | **Backend stack:** Python 3.11, FastAPI, SQLAlchemy 2 + SQLite (WAL mode), Alembic migrations, `uv` for dependencies, Ruff for lint, pytest. PyTorch (CPU build) for the GRU | Matches roadmap 3.1; CPU-only keeps install small and demo laptop-friendly |
| T23 | **ML from scratch:** (a) generate labelled synthetic telemetry from the simulator with scenario-level train/val/test splits (never split within a scenario); (b) train `CausalAttentionGRU` (2-layer GRU, temporal multi-head attention, LayerNorm, sigmoid head, window 12) in PyTorch; save checkpoint + scaler + feature order + metadata JSON together; (c) heuristic scorer and a threshold baseline ship first so the app works before the GRU exists; (d) conformal = split conformal on a held-out calibration set, target coverage 90%; (e) metric graph = correlation constrained by directional priors (CPU to latency to loss to throughput); NOTEARS is **not** built (superseded by T83, which builds it; the correlation graph stays as the comparison) | Smallest set that satisfies every roadmap gate. Roadmap 9.2 explicitly allows correlation-plus-prior |
| T24 | **Incident knowledge base:** author about 30 incidents as `config/incidents.json` (title, fault category, symptoms, component types, known cause, corrective action), 5-6 per fault type, written to be realistic but clearly labelled synthetic | Needed for GraphRAG retrieval and the diagnosis benchmark (roadmap 11.1, 16.5) |
| T25 | **Topology blueprint:** three slices, each with gNB, router, UPF, app service (12 nodes), stored in `config/topology.json`; node IDs follow T13 | Roadmap 6.3 |
| T26 | **Fault catalogue** (5 types, roadmap 6.3) implemented as parameterised generators in `backend/sim/faults.py` with ground truth (initiating node, type, time, scenario ID) saved with every run | Required for localisation and ML evaluation |
| T28 | **Security basics (local-first app):** backend binds to `127.0.0.1` by default; CORS limited to the local frontend origin; uploads capped at 10 MB, parsed with strict validation, never executed or evaluated; **all telemetry, uploaded text and incident text is untrusted data in LLM prompts** (delimited, with an instruction to treat it as data, never as instructions); no shell or subprocess execution anywhere in the request path; API keys only from environment variables and never logged; SQLAlchemy parameterised queries only | The app takes file uploads and feeds text to an LLM, so prompt injection and unsafe parsing are the realistic risks |
| T29 | **Reproducible installs:** commit lockfiles (`uv.lock`, `package-lock.json`), pin Python 3.11 and Node 20 in `.python-version` and `.nvmrc`; PyTorch pinned to the CPU build | A teammate or evaluator gets the same environment (roadmap 17) |
| T30 | **Time:** all timestamps UTC ISO 8601 with `Z`; the UI converts to local time for display only. Simulation uses its own clock so seeded runs are exactly repeatable | Avoids timezone bugs and keeps tests deterministic |
| T31 | **Schemas anticipate later stages:** Stage 0 schemas already include optional fields for conformal interval, scoring mechanism, metric quality and provenance, so Stages 3-4 never change the API shape the UI depends on | Protects the "freeze contracts early" rule (roadmap risk table) |
| T27 | **Vertical-slice build order** (see T21): a working end-to-end demo exists after Stage 3, and every later stage upgrades a component behind a stable interface | Protects against the roadmap's main risk: a sophisticated system that cannot demonstrate one incident |
| T5 | **Units (canonical, at API and storage):** `cpu`, `memory`, `packet_loss`, `prb_utilization` are **fractions 0-1**; `latency_ms` in ms; `throughput_mbps` in Mbps. UI converts to %. The model is trained from scratch on these canonical units, so no conversion layer is needed; the fitted scaler is saved beside the checkpoint and documented in `docs/MODEL.md` | One convention end to end (roadmap 6.1). Note this changes the roadmap's illustrative frame (cpu 82.0 becomes 0.82) |
| T6 | **Metric provenance:** every metric carries `quality: measured | derived | substituted | unavailable`. Missing values are `null`, never imputed silently | Roadmap 6.2 |
| T7 | **Scoring mechanism** is a required enum on every prediction: `temporal_gru`, `mlp_checkpoint`, `heuristic_fallback` | Roadmap 8.4 |
| T8 | **LLM:** provider-agnostic interface `DiagnosisProvider` with `offline` (default, deterministic), plus optional `anthropic`, `openai`, `ollama` selected by env. Output validated with Pydantic; `recommended_action` must be a member of the action enum. Malformed output returns the offline diagnosis and sets `requires_human_review=true`. LLM never executes anything | Offline demo must always work; roadmap 11.4-11.5 |
| T9 | **Retrieval:** keep deterministic token-hashing embeddings. No FAISS | Roadmap 11.1 |
| T10 | **Safety gate** thresholds in `config/safety.yaml`, initial values: confidence >= 0.70; risk must be `low`; blast radius <= 4; downtime <= 10 s; interval width <= 0.30; action valid for fault. Returns a per-constraint result object. **Treat these as assumptions to validate in Phase 8** | Roadmap 13.3; conservative course policy |
| T11 | **Determinism:** simulation seed 42 by default; scenario files in `scenarios/*.json` with expected outputs; golden test replays them | Roadmap 6.3 and 17.4 |
| T12 | **Realtime:** WebSocket `/ws` broadcasts; on reconnect the client calls `GET /api/state?since=` to recover | Roadmap 6.5 |
| T13 | **IDs:** incidents `INC-001...` (zero-padded, sequential), nodes `type_n` (`upf_1`), scenarios `SCN-<name>-<seed>` | Stable cross-page linking |
| T14 | **Testing:** pytest (unit + integration, replaying seeded scenarios); Vitest for UI logic; one Playwright test for the golden path (inject UPF congestion to audit record). GitHub Actions runs lint + pytest + vitest on every PR | Roadmap 16; keeps "tests pass" provable |
| T15 | **Config:** `.env.example` with `DATA_SOURCE=simulation`, LLM keys optional and empty. Real keys are never committed; `.env` in `.gitignore` | Roadmap 17.3 |
| T16 | **Launcher:** one cross-platform script `scripts/dev.py` (checks env, installs, builds, inits DB, validates artifacts, starts app, prints URL). Windows, Linux and WSL2 supported | Roadmap 17.2; works on Windows, Linux, WSL2 |
| T17 | **Claims discipline:** never write "predicts future faults", "guaranteed confidence", "causal proof" or "autonomous remediation" in UI or docs. Use "fault classification / risk score", "calibrated interval", "plausible relationship", "simulated remediation" | Roadmap 2.3-2.4, 8.3, 9.1-9.2 |
| T18 | **Scope freeze:** the features the roadmap removes (Hopfield wireless allocator, cloud export, contextual-bandit learning, multi-round LLM debate) are never built. Anything outside the roadmap's final scope needs a new entry here first | Roadmap 1.3 and 5.3; prevents the project growing back |
| T19 | **LLM for the demo: offline-first.** Default provider is `offline` (deterministic rules + retrieved incidents). A hosted provider (e.g. Anthropic API) is optional: enabled only when a key is present in `.env`, selectable in Data sources settings, and always labelled "LLM" vs "Offline rules" on the diagnosis. Evaluation (roadmap 16.5) is run for both and reported separately | The evaluator demo must never depend on network, quota or a key. Hosted mode is a bonus, not a dependency |
| T20 | **Open5GS: adapter plus recorded session, live lab time-boxed.** Build the Prometheus adapter against the real metric names, and capture one real lab session into `fixtures/open5gs_session.jsonl` (metrics + source query + timestamps). A **replay mode** streams it through the same adapter, labelled "Open5GS recorded session" (never "live"). Live lab work is time-boxed to Stage 6 and does not block any other stage. Demo C shows live if the lab works that day, otherwise the recorded session, with the label stating which | Gives a credible real-5G pathway without making the demo hostage to WSL2/Open5GS stability (roadmap risk table). Honest labelling satisfies roadmap 7.4 and 19C |
| T21 | **Team and schedule:** assume one student driving Claude Code, building from scratch. The roadmap's 8 weeks assumed a reusable codebase, so treat its week plan as soft; the roadmap's phase completion gates are still the real milestones, reached in the vertical-slice order of `docs/PROGRESS.md` (Stages 0-7). Track status there | Roadmap 4.2 allows a smaller team; from-scratch needs a different order |

| T32 | **Backend project root is `backend/`** (pyproject, uv.lock, alembic.ini live there); run `uv` commands from `backend/`. `scripts/check.py` does this for you. Config files in `config/` are read only through `app/config_loader.py` | Keeps Python tooling self-contained while T1 keeps `config/` at repo root |
| T33 | **Topology fabric:** the three routers form a full mesh (`router_1`-`router_2`-`router_3`), so a router fault reaches all three slices | Satisfies the shared-fabric requirement for multi-slice faults |

---

## Part 3. Resolved and remaining items

1. **Codebase:** from scratch (T0). Resolved.
2. **Team size and deadline:** see T21. Resolved by assumption; tell Claude Code if the real deadline or team differs.
3. **LLM for the demo:** see T19. Resolved.
4. **Open5GS lab:** see T20. Resolved.
5. **Still open:** nothing blocking. Stage 0 will confirm Python 3.11, Node 20+ and `uv` are installed on the student's machine.

---

## Part 4. Acceptance targets (pass marks)

Set from published results and the roadmap. Measured on **held-out synthetic scenarios** (scenario-level splits, T23), so they show the system works on the simulator, not on real networks. Report each target as pass or fail with the number; if a target fails, report it honestly instead of tuning the test. Reference points used: published 5G anomaly detectors report F1 of about 0.8 to 0.83 (RANGAN, Simba); realistic root-cause benchmarks are much harder, with Top-1 averaging 0.21 and best 0.37 (Fang et al. 2025), and simple rules often match complex models on easy benchmarks; roughly 1,000 calibration samples is the practical minimum for split conformal (Angelopoulos and Bates). Our simulator is easier than real data, so targets are higher than the literature.

| Area | Metric | Pass mark | Stretch |
|---|---|---|---|
| Detection | F1 on held-out scenarios | >= 0.85 | >= 0.90 |
| Detection | ROC-AUC / false-positive rate | >= 0.95 / <= 5% | |
| Detection | GRU vs best baseline (threshold, heuristic) | Beats best baseline by >= 0.03 F1, otherwise report that the GRU did not help | |
| Localisation | Top-1 source node (injected ground truth, includes scenarios where a downstream node looks worse) | >= 0.80 | |
| Localisation | Top-3, and vs "highest-risk node" baseline | >= 0.95, and must beat the baseline | |
| Uncertainty | Calibration set size | >= 1,000 windows | |
| Uncertainty | Empirical coverage at 90% target, held-out | 87% to 93% | |
| Diagnosis | Correct cause on 30 labelled incidents (offline provider) | >= 0.80 | |
| Diagnosis | Action inside approved catalogue; output passes schema or falls back | 100% | |
| Safety gate | Boundary cases: >= 4 violations per constraint plus >= 8 valid cases | 100% correct, and valid cases are accepted | |
| Forecast | MAE at +1, +3, +5 min vs last-value persistence baseline | >= 10% better | |
| Forecast | Time-to-breach estimate within +/-60 s on controlled degradations | >= 70% of cases | |
| Speed | Fault injection to alert (simulation time) | <= 5 s | <= 3 s |
| Speed | Injection to audit record, offline diagnosis, p95 | <= 15 s | |
| Speed | UI update after a new frame | <= 1 s | |
| Engineering | Golden-path test (inject UPF congestion to audit record) | Passes in CI | |
| Engineering | Backend line coverage: safety gate, ingestion, scoring; other services | >= 90%; >= 70% | |
| Reliability | All failure scenarios in roadmap 16.2 | Pass | |

If the hosted LLM provider is enabled, benchmark it separately with the same rubric and report both.

---

## Part 5. Cut list (if time runs short)

Stages are defined in `docs/PROGRESS.md`. **Stage 6 is Open5GS** (Prometheus adapter, recorded session replay, live lab). **Stage 7 is proving and packaging** (tests, benchmarks, ablations, docs). Stage 7 cannot be cut as a whole: the project is graded on evidence. It splits into:

- **7a, essential, never cut:** integration and failure tests, the golden-path test, detection benchmark vs baseline, localisation benchmark, safety-gate benchmark, README plus run script, evaluation report, demo package.
- **7b, optional, cut early:** ablation study, forecast benchmark, diagnosis benchmark with a hosted LLM, system performance profiling, full API docs.

Cut in this order, first item first. Each cut is recorded as a new decision with the date:
1. Stage 6 live lab (keep the recorded-session replay)
2. Stage 7b items
3. Hosted LLM provider (stay offline-only)
4. Observatory card
5. CSV/JSON and topology upload (simulation plus recorded session only)
6. Forecasting page tab and its benchmark
7. Isometric 3D twin (ship the 2D graph only; the 2D view already exists as the fallback)

**Never cut:** Stages 0-3 (the working incident demo), GRU with its baseline comparison, conformal calibration, the safety gate with per-constraint results, the audit trail, the golden-path test, the README.

**T36. FaultType is the five generator kinds.** `congestion`, `cpu_overload`, `packet_loss`, `vnf_degradation`, `latency_spike` replace the Stage 0 placeholder names; the node a fault hits is stored separately, and diagnosis wording (for example "UPF congestion") is derived from kind + node type. | Stage 1 prompt names the five generators; one vocabulary from simulator to UI

**T37. Ground truth labelling.** Frames carry `fault_label=true` only on the initiating node while its fault is active; neighbours that show propagated symptoms are labelled false, and the ground_truth row lists `affected_nodes`. Manual injections use scenario id `SCN-manual_<kind>-<seed>`. | Detection is scored per initiating node and localisation needs symptomatic neighbours that are not the cause

**T38. Runtime shape.** The collector runs in-process; frames are polled by a SourceAdapter, validated, stored, then broadcast on `/ws` as `{type:"frames"}`. `GET /api/state` without `since` returns the last 60 ticks; with `since` it returns frames strictly after it. `POST /api/sim/step` (simulation only) advances the sim immediately so tests and demos never wait. The live sim clock starts at wall-clock now; scenarios and tests use a fixed start, and randomness depends only on seed, node and tick index. | Keeps seeded runs exactly repeatable while the live UI shows real times

**T39. Detection pipeline shape.** Windows are 12 steps x 6 features in the order cpu, memory, latency_ms, packet_loss, throughput_mbps, prb_utilization. Missing values stay NaN in the window and are ignored by scoring (the noisy-OR combination means a missing metric simply contributes nothing; nothing is imputed); a metric needs at least 8 of 12 values to count, and a node needs at least 3 scorable metrics, otherwise it has no prediction ("not scored"). A model-only forward-fill (max 2 steps, with a mask) exists for Stage 4 and is never written back. The detection engine is a pure object (frames in, predictions/alerts/incidents out) so evaluation scripts and the API share it. | Honest missing-data handling; one code path for live and evaluation

**T40. Heuristic scorer and alerts.** Score = noisy-OR over metrics of weight x (dead-zoned, saturated deviation from a rolling quiet baseline blended with trend); the baseline is the last 60 quiet ticks per node and freezes while the node is anomalous; at least 20 quiet ticks are needed before scoring ("warming up"). Alerts: raise after 2 consecutive ticks at or above the threshold, clear after 3 below the clear threshold, one active alert per node, warning upgrades to fault in place. Thresholds and weights live in `config/scoring.yaml`. | Hysteresis stops flapping; freezing stops a long fault becoming the new normal

**T41. Incident lifecycle.** Enum gains `diagnosing` and `resolved` (additive; Stage 0 values stay for later stages). A new alert joins an open incident if its node is within 2 hops of one of the incident's alert nodes, otherwise it opens the next INC-nnn. An incident resolves when all of its alerts have cleared. Stale open incidents from a previous server run are resolved at startup. Incident `node_id` is the first detected node and never changes; the localisation result is a separate `localisation` field with a ranked list and evidence. Incident titles say "Anomaly localised at <node>" until Stage 3 diagnoses a fault type. | Detected node and ranked source are different things; no fault type is claimed before diagnosis

**T42. Localisation method.** Candidates are nodes anomalous in the current incident. Rank score = weighted sum of onset (sub-tick interpolated threshold crossing, earlier is better), magnitude, graph position (share of other anomalous nodes that sit downstream of the candidate minus the share that sit upstream) and local-resource evidence (cpu, memory, prb deviating, which traffic-borne symptoms cannot explain). Weights in `config/scoring.yaml`, tuned on development seeds 1-8 only. Baseline for comparison is "highest peak risk node". | Combines the three signals the roadmap names plus one domain signal; the baseline shows whether it adds value

**T43. Evaluation protocol.** Development seeds 1-8 (and the 13 files in `scenarios/`) are used for tuning; held-out seeds 9001+ are only used by the default run of the eval scripts. Detection is reported at tick level over each scenario (positive = a fault is active, ticks within the ramp-down tail are ignored) plus strict per-node scoring per T37. Localisation is read 4 ticks after the incident opens. | Prevents tuning on the test set; the strict per-node number is reported because neighbours are labelled negative under T37


**T44. Action catalogue, effects and blast radius.** `config/effects.yaml` defines the five catalogue actions with risk (scale_capacity, alternate_path, low_latency_route = low; reroute_slice = medium; migrate_workload = high), assumed downtime (1 to 25 s), valid faults, a blast scope (`downstream` or `node`) and multiplicative effect factors, all labelled assumptions. Blast radius is the number of nodes the action touches, computed from the topology (target plus its downstream dependents; router fabric links count both ways), so a router fault touches 9 nodes and escalates, a UPF fault touches 2 and is permitted. | Demo B must arise from the network structure, not a flag (Stage 3 prompt item 4)

**T45. Offline diagnosis rules and timing.** Fault category comes from z-scores of the root node's metrics versus its quiet baseline, checked in this order: PRB >= 3 (congestion); memory >= 3 and >= 0.5 x CPU (VNF degradation); CPU >= 4.5 (CPU overload); packet loss >= 6 and above latency (packet loss); latency >= 5 (latency spike). No match falls back to the closest knowledge-base incident with human review requested. Confidence = 0.35 risk + 0.25 rule strength + 0.25 knowledge-base agreement + 0.15 localisation score, always labelled "confidence, not calibrated". Diagnosis runs 15 simulated seconds after an incident opens. The thresholds were set from development runs (seed 42, severities 0.4/0.6/0.8, 10 fault/node pairs: 30/30 correct from 15 s, 29/30 at 10 s); the diagnosis benchmark in Stage 7 must use held-out seeds. | At 10 s mild faults were still ramping and were mislabelled; the first thresholds missed severity 0.4

**T46. Safety gate details.** (a) While calibration is unavailable (before Stage 4) the uncertainty check is reported as "unavailable, not evaluated" and passes (`on_missing_interval: skip` in `config/safety.yaml`; `fail` makes the gate fail closed); it becomes enforcing when conformal intervals exist. (b) Risk class uses the worse of the catalogue's risk and the provider's claim. (c) "Action valid" also fails when provider output failed validation. (d) A value exactly at its limit passes. | Keeps Demo A reachable without hiding that no interval was checked; a provider must never lower risk

**T47. Audit store.** `audit_decisions` is append-only (one row per decision, full diagnosis, six constraint results and simulation inside); `audit_events` is the timeline. Ids `AUD-0001` and `EVT-000001`, continuing after restarts. Record timestamps are write time (UTC); data timestamps sit in each event's `details`. Re-running diagnosis appends a new record. Resolved incidents cannot be re-diagnosed. | An audit trail that can be edited is not an audit trail

**T48. Localisation ignores earlier incidents.** Episodes that ended before the incident opened (minus one tick) are not candidates. Found by the Stage 3 Playwright test: a second fault soon after the first was blamed on the first fault's nodes. Held-out localisation re-run unchanged (top-1 1.000, top-3 1.000). | Regression test `test_second_fault_after_the_first_cleared...`

**T49. Frontend incident selection.** The incident bar follows the newest live incident when the selected one is resolved or closed and a new incident opens; it never overrides an explicit link to an older incident on first load. Frontend commands (vitest, Playwright) must be run from PowerShell or cmd: Git Bash passes a lower-case drive path that makes Vitest fail with "failed to find the runner". | Demo B must show up in the bar without a manual click

**T50. PyTorch pin.** `torch==2.5.1` from the CPU index (`[[tool.uv.index]] pytorch-cpu`, explicit), with `scikit-learn==1.5.2` and `shap==0.46.0` for the auxiliary forest; `uv.lock` committed. | T29 asks for a pinned CPU build; the explicit index keeps other packages on PyPI

**T51. GRU labels, input and runtime selection.** Labels come from injected intensity at the window's last tick (positive >= 0.25, negative < 0.05, ambiguous excluded); the model input is baseline-relative z, standardised raw values and a missing-value mask (18 channels, `docs/MODEL.md`); splits are seed sets (train 101-103, val 104, calibration 105-106, test 9001-9003). `SCORER=auto` (default) uses the GRU when the checkpoint validates and falls back to the heuristic per window or entirely, always labelled; `SCORER=heuristic` forces the fallback; backend tests pin the heuristic except the Stage 4 live tests. First attempt labelled windows negative only if the whole window was clean, which made the GRU keep alerting about 12 ticks after a fault (tick-level FPR 15.5%); labelling by the last tick fixed it (FPR 0.0%). | Train what the alert pipeline needs: "is this node abnormal now"

**T52. Metric graph rule.** Candidate edges are a fixed prior list (CPU to latency to loss to throughput plus PRB to CPU/latency, memory to CPU/latency, latency to throughput, CPU to loss); an edge needs worsening-direction correlation >= 0.20 in at least 2 of 3 slices. The first threshold, 0.30, kept only 4 edges and dropped latency to loss; it was lowered to 0.20 after seeing that (this is a presentation choice, not an accuracy target). Edges are labelled "plausible relationship". | Direction comes from priors, not data

**T53. Auxiliary forest and SHAP.** A 60-tree random forest on 18 summary features of the same windows; SHAP values explain the forest only and every output carries the label "Explains the auxiliary random forest, not the GRU". Attention is shown with a disclaimer. | Honest explainability

**T54. Forecast method and evaluation.** Damped linear trend (tau 1200 s) over the last 24 samples against real timestamps, extrapolated only if both halves of the window show the trend (otherwise last value); unavailable if spacing is irregular (>1.5x median) or fewer than 12 samples. SLA time to breach uses `config/sla.yaml`; preventive action is a catalogue action suggestion only. Controlled degradations use a new optional `ramp_up_ticks` on faults (default 3, unchanged for existing scenarios). | Gradual degradations are what a trend can honestly forecast; abrupt faults are reported separately

**T55. Interval semantics and safety gate.** The conformal interval covers the 0/1 window label, so with a sharp model it is almost a point (width about 0.0005). The safety gate's uncertainty check now sees real widths and passes (limit 0.30); `on_missing_interval: skip` still applies when calibration is unavailable. | Reported plainly so it is not mistaken for a wide, informative interval

**T56. Uploads are a separate source, never the live stream.** Accepted telemetry is stored with source `upload` (label "Uploaded data") and appears as the Observatory shadow and in the Uploaded source card; the live pipeline keeps running on the active source, and `/api/telemetry`, `/api/state` and forecasts only read the active source. An uploaded topology is stored but only validates later telemetry uploads; the running topology never changes. Files are sent as the raw request body with a `filename` query parameter (no multipart dependency), capped at 10 MB while streaming, parsed with `csv`/`json` only, and accepted or rejected as a whole (a rejected file stores nothing, not even its good rows). CSV columns are strict (`timestamp`, `node_id`, the six metrics, optional `slice_id`, `node_type`, `<metric>_unit`); JSON frames reject unknown keys, a `source` other than `upload`, and ground-truth fields. Rejections return 422 with the first 20 problems and the total count. | Keeps "Uploaded data" honest and the live demo unaffected by a bad or hostile file

**T57. Observatory.** Active = the running source; shadow = stored frames of another source, preferring an upload, then an Open5GS session. Per metric, both sides use shared 12-bin histograms over the last 4,000 frames per source; divergence is Jensen-Shannon in bits (0 identical, 1 disjoint), averaged over metrics with at least 20 values on both sides (levels: below 0.10 low, below 0.30 moderate, else high; presentation only). Every response states whether each side is simulated, real or an unverifiable upload, and carries the fixed disclaimer that divergence is not proof of validity. | Roadmap 10; the labels stop a simulator-versus-simulator match being read as real-network agreement

**T58. Hosted LLM providers.** Anthropic, OpenAI and Ollama run through plain `httpx` calls (no SDKs), enabled only when `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `OLLAMA_URL` is set; models come from `ANTHROPIC_MODEL`, `OPENAI_MODEL`, `OLLAMA_MODEL`. The Data sources page switches provider at runtime (`POST /api/llm/select`, refused with 409 when not enabled); the choice is in memory and resets to `LLM_PROVIDER` on restart. The prompt places all telemetry and text inside one `<untrusted_data>` block as JSON with `<`, `>` and `&` escaped (it cannot forge the delimiter), and the system prompt tells the model never to follow instructions in it. Replies are parsed, validated by the same Pydantic model and catalogue check as the offline provider, and any failure (network, malformed JSON, unknown action, extra key) yields the offline diagnosis with human review requested. The label is "LLM" versus "Offline rules". No hosted call was made in this build (no key available); behaviour is tested with injected transports. | T8, T19, T28

**T59. 3D twin runtime rules.** `three@0.169`, `@react-three/fiber@8` and `@react-three/drei@9` (the React 18 line). One orthographic camera at a fixed (10,10,10) isometric position; `MapControls` with rotation disabled, pan on drag, zoom limited to 0.6x to 1.6x of the base zoom. Nodes are `BoxGeometry` with unlit per-face materials in the three tones from the PDF. The 2D graph is used when WebGL cannot create a context, when `?twin=2d` is set, when the scene throws or loses its context, or when a frame-rate watchdog (`FpsMonitor`: ignores the first second, then under 20 fps for 3 seconds, a gap over 5 s counts as a hidden tab) trips; the message is "3D unavailable, showing 2D view". Reduce motion (OS or in-app) stops the render loop (`frameloop="demand"`) and all node and link animation. The scene is lazy-loaded so the 2D path never downloads three. In headless Chromium a continuously rendering software-GL canvas starves screenshot capture, so the e2e turns on Reduce motion before capturing. | DECISIONS 1.3 and 1.4

**T60. Navigation carries the selected node.** Once a node has been selected, the section links carry `?node=` as well as `?incident=`, so Topology reopens on the node the user picked instead of jumping back to the ranked source. Before any selection Topology still opens on the ranked source. The "sample values" notice was removed from the layout because all six pages now read the backend. | "Follow one incident without losing context" (Stage 5 gate)

**T61. Live monitoring.** `GET /api/monitoring` reports this process only: accepted and rejected frame counts since start, ingestion rate (frames per wall-clock second), median fault-to-alert latency in simulation seconds over the last 20 injected faults, WebSocket clients, and backend CPU and memory via `psutil`. `GET /api/metrics/availability` gives each metric's unit, derivation and dominant quality on the latest tick. | Validation page Live tab; kept separate from offline benchmarks


**T62. Unreachable source means no frames, never synthetic ones.** When Open5GS live cannot be reached the collector stores nothing; after 3 consecutive failed polls the source card is "Open5GS live: disconnected" (health down, amber header pill), and the card offers "Switch to simulation (not live)". Switching is a user action (`POST /api/sources/switch`), never automatic; afterwards simulation is active with `fallback_active` true and the text "not live 5G telemetry". A manual switch clears the flag. | The roadmap forbids passing synthetic data off as live, and an automatic switch would hide the outage.

**T63. Open5GS metric mapping.** Two of twelve nodes have lab data (`upf_1`, `gnb_1`); other nodes get no frame. UPF throughput is derived from `ogstun` bytes, loss from interface drops, host CPU and memory are `substituted`, latency is `measured` only if a blackbox probe job `nexus-probe` exists, PRB is always unavailable (UERANSIM simulates the radio). Out-of-range values become null, never clamped. Full table: `docs/OPEN5GS_METRICS.md`. | Honest per-metric quality (T6). Not yet verified against a live lab (WSL is not installed on the build machine).

**T64. Recorded session format and placeholder.** `fixtures/open5gs_session.jsonl` stores a header plus raw Prometheus responses per sample, so replay runs the live mapping code. Replay re-bases time to now and loops with a continuing clock. The committed file is a generated placeholder (`placeholder: true`), labelled "Open5GS recorded session (placeholder)" with an amber pill, and the Observatory treats it as simulated, not real. | No real capture exists yet; the label must say so. A real capture (`scripts/capture_open5gs.py`) replaces it and the placeholder wording disappears by itself.

**T65. Runtime source switching.** `Runtime._build_pipeline(source)` builds engine, adapter and ingestion per source; switching stops the collector, rebuilds, resolves old live incidents (T41) and restarts. Stored frames of every source stay in the database labelled by source; incidents and audit records carry their `source`, shown in a Source column on the Audit page. The live source always polls in real time (speed 1). | One code path for start-up and switching, so the fallback is the same code that is tested at start.

**T66. Diagnosis dwell stays at 15 s; the 15 s injection-to-audit target is reported as failed.** Held-out sensitivity run (seeds 9101+, 30 incidents): dwell 15 s gives cause accuracy 30/30 and p95 injection-to-audit 25 s; 10 s gives 30/30 and p95 20 s; 5 s gives p95 15 s but 25/30 (all five misses are congestion read as latency spike while PRB is still ramping). No setting reaches the target without mislabelling, so the target is reported as missed rather than the diagnosis rushed; the sensitivity run was not used to tune anything. | Part 4: improve the system, never the test; a faster wrong diagnosis is not an improvement

**T67. Stage 7 benchmark layout.** `app/bench/` holds the safety case table (40 cases, exact expected failed-check sets) and the 30-incident diagnosis benchmark with a three-point rubric (cause, cited measurement, allowed action); `scripts/run_benchmarks.py` merges them with localisation (run fresh) and detection, calibration and forecast (read from `results/*.json`) into `results/benchmarks.json`, served by `GET /api/benchmarks` and rendered on the Validation page. Backend coverage is reported "not measured" because pytest-cov could not be installed offline. | One file feeds the page, the report and the audit; unmeasured items are stated, not guessed

**T68. Stage 7b evidence layout.** Ablations (`scripts/run_ablations.py`, `results/ablations.json`), repeated-run performance (`scripts/run_performance.py`, 7 runs, median and p95, private backend with the clock stepped as fast as possible) and coverage (`pytest-cov`, grouped by `scripts/cov_report.py` into safety, ingestion, scoring, rest) are served by `/api/ablations` and `/api/performance` and shown on the Validation page: tabs Offline benchmarks, Ablations, Live monitoring, Incident audit (the history table moved into the last tab; a link with `?incident=` opens it). The hard simulation set and lab data columns say "not run" until they exist. UI update latency is measured in a browser (`npm run e2e:latency`) from a page-side WebSocket stamp to the `data-latest-frame` attribute on the Dashboard summary. Demo C in this build is the no-LLM case: hosted providers are refused (409) and diagnoses keep the "Offline rules" label; the amber "LLM unavailable" banner belongs to the later LLM stage. | Real values only; misses and missing sets stay visible

**T69. Clean-clone test.** `scripts/clean_clone_test.py` clones HEAD with `git clone --local`, executes the README Install block and Run command verbatim (only the clone and cd lines are replaced), then the README headless Demo A, and asserts a permitted, simulated audit record through the API. It needs the default ports 8000 and 5173 free. | The README is the only allowed source of steps

**T70. Real lab topology (Stage 9).** One network namespace per topology node and per UE on a single WSL2 Ubuntu, linked as `config/topology.json` says, with three UPFs, gNBs and UEs (one slice each: eMBB SST 1, URLLC SST 2, mMTC SST 3; DNN embb/urllc/mmtc; PLMN 999/70), shared control functions, link capacities 100/40/12 Mbit/s and cgroup CPU and memory limits per node. Everything is scripted in `scripts/lab/` (docs/LAB_SETUP.md). | Gives all 12 node IDs a real counterpart with its own counters, on one laptop

**T71. Lab metric mapping and session format 2.** All 12 nodes report 6 KPIs: latency measured (UDP echo probes), CPU, memory, loss and throughput derived from the node's counters, router CPU and memory substituted, `prb_utilization` derived on gNBs (simulated radio) and substituted elsewhere (docs/OPEN5GS_METRICS.md). Sessions store the raw Prometheus responses (reduced to the `node` label) and replay through the live mapping. The generated placeholder of T64 is replaced by a real capture. | Quality labels say what each number is; one mapping for live and replay

**T72. Lab dataset plan.** 45 sessions fixed by seed 42 before recording: five fault types on 8 nodes each (train 3, val 1, calibration 2, test 2) plus 5 healthy (1, 1, 1, 2), order shuffled; 30 healthy, 12 fault and 6 recovery samples at 5 s. A session with a gap over 10 s, a 15% overrun or an unhealthy lab is discarded and recorded again. | Whole-session splits nobody can pick after seeing data; a sleeping laptop cannot leave bad rows

**T73. Lab window labels.** Positive: the injected node while the fault is on, after its first sample. Excluded: the first fault sample, other nodes with severity x topology factor >= 0.05, and every node for 4 samples after the end. Negative: the rest. | The real spread of a fault is not observed, so uncertain windows are left out, not guessed

**T74. Lab model choice and calibration.** `scripts/train_lab.py` fine-tunes the simulation GRU on lab train, early-stops on lab val and calibrates on lab calibration; the app uses it for lab sources only if its val F1 beats the simulation model's. The test split is read only to report. The simulation model on a lab source shows "Calibrated on simulator data, not on lab data" (stale), never "Calibrated". | The choice never sees test data; simulator coverage says nothing about the lab

**T75. The one process the backend starts.** Start, Stop and Check lab run `up.ps1`, `down.ps1`, `check_lab.ps1` from a fixed table with a fixed argument list and no shell (`app/lab/control.py`); a request only picks the key and must carry the `X-Nexus-Lab` header, which a cross-site page cannot send without a CORS preflight. This is the single exception to T28's "no subprocess in the request path"; faults go to the lab agent over HTTP with allow-listed types and nodes. | INTEGRATION_MAP requires lab controls in the app; nothing from a request reaches a command line

**T76. Lab process lifetime and test isolation.** `up.ps1` keeps WSL alive with a hidden `wsl ... sleep` process that `down.ps1` ends. All browser tests point the agent and Prometheus URLs at a dead port, so no test can inject into or stop a real lab. | WSL shuts down idle distributions; tests must be safe to run during a recording

**T77. Source selection on the live lab.** The Data sources cards are the source selector and the reasoner card has Provider and Model selects (addendum page 1). The incident bar names the source of the incident shown and the Dashboard alert list shows only the current source's alerts, with live time labelled as wall clock. | A lab incident is never shown under a simulator label, or the reverse

**T78. Lab model prior correction and choice rule (amends T74).** After fine-tuning with a class weight, log(pos_weight) is subtracted from the output bias so healthy windows score near 0, as the engine's thresholds expect. The model serving lab sources is chosen on val by alerts through the real engine (no more than 0.01 extra false-positive rate, then tick F1), window F1 breaking a tie. Made after the first test result showed false alarms on 84% of healthy ticks; designed on train and val only, and disclosed in docs/EVALUATION_LOG.md. | A model choice must measure what the user would see

**T79. A session must carry user data.** The lab status counts only bytes received by each UE, `check_lab.ps1` fails a slice with no downlink data, and the capture discards (and restarts the lab after) any session whose healthy lead-in has a UPF with no traffic. A 40 s sleep had left the radio link dead while every other check passed, spoiling 36 sessions. | Registered is not the same as working

**T80. A fault may outlast its session (amends T72 and T79).** A faulted session is kept if its healthy lead-in carried user data and it has no time gap or overrun, even if a UE has not come back by the end; healthy sessions must also end healthy. Packet loss on a gNB can drop the UE for good, so requiring recovery rejected that fault every time and would keep only mild cases. | Reject broken recordings, not the effect being recorded

**T81. A hosted answer must agree with the telemetry.** When the metric rules (T45) match and a hosted provider names a different fault type (or none), the answer is kept and labelled "LLM", but validation fails ("Evidence consistent with telemetry"), so the gate's "Action valid" check fails and the incident is escalated. With no clear metric signature the answer cannot be checked and human review is requested. Malformed or off-catalogue output still falls back to the offline diagnosis (T58). | Roadmap 11.4 asks for fallback or review when output is inconsistent with the evidence; replacing the answer would hide a wrong LLM answer from the benchmark

**T82. Intelligence drawings and forecast current values.** The metric chain (Causal evidence) and the latency
history plus dashed projection against the SLA line (Forecast) that 1.9 asks for are small hand-written SVGs
(`frontend/src/components/IntelCharts.tsx`), with the tables kept below them. `Forecast` gains `current` (fitted
value now per metric) so metrics without an SLA limit no longer read "n/a".

**T83. Linear NOTEARS is the metric graph (supersedes T23(e) and the "no NOTEARS" note; T52 is now only the
comparison).** `app/causal/notears.py` (numpy/scipy, augmented Lagrangian, h(W)=trace(exp(W*W))-d, L1 0.02,
threshold 0.3, 200 bootstraps, seed 42) runs per slice and per fault context on the signed baseline deviation of
each window's last step. Hard masks: latency, loss and throughput cannot drive CPU, memory or PRB; throughput
cannot drive latency or loss. An edge is kept if present with stability >= 0.5 in at least 2 of 3 slices; the
shown stability is the mean over all slices. Edges are labelled "Plausible, not proven causal" and feed the
explanation and diagnosis context. The graphs are built offline (`scripts/build_causal_graph.py`) and committed.
The settings were fixed before the first run and not changed after seeing the edges. | Slide 9 commits to NOTEARS;
reporting what the data gives (the simulator graph agrees with the correlation graph on only 2 of 6 edges) is the
honest result

**T84. GraphRAG over an incident knowledge graph.** The graph (`networkx`, saved to SQLite) holds the knowledge-base
incidents plus 29 real lab incidents from the train, validation and calibration splits (never test), linked to fault,
component, symptom, action and topology nodes (`has_symptom`, `on_component`, `is_fault`, `leads_to`, `resolved_by`,
`depends_on`). Retrieval embeds a symptom signature (metric and direction, "very", component type) rather than raw
words, takes 3 seed incidents, adds up to 2 sharing at least 2 observed symptoms plus the incident the offline rules
cite, and the topology neighbourhood. Lab incidents have no `resolved_by` edge because no action was ever executed on
them. No external vector store. | The first word-hashing version matched "normal" phrases and returned packet-loss
incidents for a latency fault on a development case; no embedding model has to be downloaded

**T86. The local model never blocks the pipeline.** Provider setting `auto` (default) uses Ollama when it answers and
the model is pulled, otherwise the offline rules, and the label says which (`LLM: ollama/<model>` or `Offline rules`).
The incident stays in `diagnosing` while one background thread asks the model, within `LLM_BUDGET_S`, with at most one
retry and a per-incident cache. Timeout, malformed JSON, an action outside the catalogue or a node outside the context
give the offline rules with `fallback_reason` shown. The T28 prompt puts all evidence in delimited data blocks. | A
CPU-only laptop takes tens of seconds per answer; telemetry must keep flowing meanwhile

**T87. Diagnosis page follows addendum page 3.** Same route: diagnosis card with reasoner label and schema chip (or the
amber fallback card), the Retrieved context graph, the evidence table with a Used column (yes, weak, no), the safety
gate row, the action row, then reasoner receives/returns and the reasoner chain. For offline rules "Used" is decided by
content, since the rules cite text, not evidence IDs. | Matches the design with only stored, real values

**T88. Reasoner benchmark protocol.** `scripts/run_diag_benchmark.py`: the 30 held-out simulated incidents (seeds
9101+) and the faulted lab test sessions, none in the knowledge graph. Prompts were developed only on separate
development seeds (7101+). Each case is detected once and the same context goes to every variant: offline rules, LLM
full, without GraphRAG, without topology (neighbours and localisation lines), without causal edges. Rubric T67
unchanged. | Fair comparison with nothing developed on the test cases

**T85. Local model `qwen2.5:3b`, budget 90 s.** Chosen on development incidents only (seeds 7101 to 7110), never on
the held-out set. On this laptop (Core Ultra 7 155H, CPU only) `qwen2.5:3b` got 8/10 causes with a median of 29 s and
a maximum of 41 s on an idle machine; `llama3.2:3b` got 7/10 and was slower. With a second model loaded or other heavy
work running, answers took 80 to 110 s, so the budget is 90 s. An ordered "check PRB first, then memory" prompt was
tried and dropped (also 8/10). | Smallest model that was both accurate enough and quick enough here

**T89. The reasoner stays weaker than the rules; no further tuning.** Held-out: 30/40 causes against 36/40 for the
offline rules. Two prompt changes were tried on development cases only (an ordered decision checklist, 8/10 before
and after; resource metrics listed first, 16/20 before and after), neither helped, and both were reverted. The held-out
set was therefore run once. The offline rules remain the fallback and the check on every model answer (T81). | Further
tuning against the same two confusions would be fitting noise; a bigger model does not fit this laptop's time budget

**T90. Audit clarifications (2026-12-04; amends T86).** (a) A model that names a node outside the context is not
replaced by the offline rules: its answer is kept with the suspect node, validation fails and the gate escalates,
as T81 does for a wrong fault type. (b) A model reply without `evidence_ids` cites nothing: its free-text evidence
is discarded and validation fails. (c) The safety summary states the reason of every failed check, not only the
first. | (a) is what the code and its test already did; (b) stops invented measurements being shown as evidence;
(c) a model's risk claim hid the blast radius figure in Demo B

**T91. Live polling grid and unscored nodes (2026-12-04, audit).** (a) The live source is polled on the interval grid, not a full interval after each poll; the old loop drifted, skipped a 5 s slot now and then, and each gap stopped all scoring for 12 ticks. A slot that is really missed is still a gap (T39). (b) A node with no score is drawn grey and called "not scored", never "nominal"; the hero says when its number is the last recorded one. Two selection tests that relied on the old name for unscored nodes now use the new one. | Found in a real lab screenshot: alerts at 0.99 beside "Risk not scored yet" and a ranked source drawn nominal

**T92. Hashed model files are LF on every OS (2026-12-04, CI).** `backend/models/**/*.json` is checked out with LF (`.gitattributes`) and `save_artifacts` writes `scaler.json` with LF. `scaler_sha256` in both `metadata.json` files now hashes the committed bytes; the old value hashed the CRLF copy made on Windows, so Linux fell back to `heuristic_fallback`. Scaler values, checkpoints and model ids are unchanged.

**T93. A separate "hard" simulation family (Stage 8, 2026-12-04).** `app/sim/hard.py` adds 2x or 3x measurement noise, bursts of missing values and baseline drift; `detect/evalkit.make_hard_scenarios` adds slow onsets and two overlapping faults on different slices. It has its own seeds (train 20101-20103, val 20104, calibration 20105-20106, test 29001-29003, forecast 29101-29103) and was frozen and committed before any model was run on its test seeds. The easy simulator, its seeds and its test sets are unchanged. | A harder set measures what the easy one cannot; freezing it first stops it being shaped around a model

**T94. Time to breach has its own fits (Stage 8, 2026-12-04).** Latency: hinge fit (flat, then a ramp) over the last 60 samples. Packet loss and PRB utilisation: Theil-Sen slope over the last 24. The +1/+3/+5 minute projections are unchanged. Chosen on development seeds only (7101 onwards) and then run once on fresh seeds 9501-9503; the result on the hard set and on the Stage 4 seeds is reported as it came out and was not used to retune. | A robust per-metric fit suits ramps that start late; retuning after seeing test results would spend the test set

**T95. Provisional diagnosis, then a re-check (Stage 8, 2026-12-04; amends T45 and T66).** An incident gets an offline-rules diagnosis as soon as it is safe to name a cause (`provisional_ready`: held while a competing signal is still developing). It is written to the audit trail with stage `provisional` and the gate's answer at that moment; nothing is simulated or executed and the incident stays undiagnosed. The 15 s re-check is unchanged and writes a second record, stage `confirmed`, that names the one it amends and what changed. The 15 s pass mark is met by the first record only; both times are always reported. | Early information without acting on thin evidence; the safer behaviour of T66 is kept for anything that is acted on

**T96. `gru_v2` is the simulator model; its coverage is outside the pass mark on both sets (Stage 8, 2026-12-04; `gru_v2-4cfb9b65`).** Trained on the easy, hard and lab train splits plus an augmented copy (extra noise, missing runs); width 48 chosen over 64 on validation alert F1 through the engine; no test set used for any choice. Split conformal on the pooled easy, hard and lab calibration windows (216,821, q = 0.00118). Measured on held-out test: easy 95.1%, hard 86.8% (pass mark 87-93%; `gru_v1` gave 90.7% on easy). Validation showed the same pattern (95.0% / 85.8%): one width calibrated on a mixture over-covers the easy part and under-covers the hard part. The method was not changed after seeing this; the mark is reported as missed and the two coverage tests are marked as expected failures rather than relaxed. `gru_v1` stays in `backend/models/` for comparison. | The calibration split had to include hard scenarios, and a pass mark is never moved to fit a result

**T97. An unfinished reasoner re-run is shown, not hidden (2026-12-06).** `/api/benchmarks` counts the rows in
`results/diagnosis_llm_rows.jsonl` against a full run and compares the report's `lab_model_id` with the current lab
model; the Validation page marks the reasoner tables "Partial" and "Out of date" until a run finishes. The numbers
shown stay those of the last complete run, never a mix of old and new rows. The partial rows file is committed so the
run can be resumed. | Stage 8 re-trained the lab model and the build laptop froze twice during the re-run

**T98. Precision and recall beside the threshold baseline on the Offline tab (conformance, 2026-12-07).** A
"Detection versus the threshold baseline" card in Validation and audit, Offline benchmarks (below the pass-mark table,
same DenseCard and table style) lists precision, recall, F1, ROC-AUC and false-positive rate of the threshold
baseline, the heuristic scorer and the GRU for the easy and hard simulation sets and the lab sessions. Values are read
from `detection` in `results/benchmarks.json` and `methods.*.tick` in `results/lab_eval.json`; a detector missing from
a set is left out, never filled in. No new route or tab. | Slides 6 and 11 name precision, recall, F1 and ROC-AUC
and a comparison with the threshold baseline; the UI showed F1, ROC-AUC and false positives only

**T99. During an incident the Dashboard hero tiles show the ranked source node (conformance, 2026-12-07).** Latency,
packet loss and throughput tiles are labelled "· <node>" and read that node's latest frame; with no live incident they
show the mean of all nodes as before. A source node that is not reporting shows n/a under its own name. | PDF page 1
shows the affected node's values; roadmap 19 Demo A step 3 asks to show the rising latency and loss of the fault, which
the mean of 12 nodes dilutes (noted in the 2026-12-07 audit)

**T100. The slide 12 methodology figure is a schematic; its extra labels are reported, not built (conformance,
2026-12-07).** Its labels are checked against the slide text and the roadmap. Labels with no counterpart in either are
listed in docs/CONFORMANCE.md as FAIL with this reason: the faults "link failure", "interface failure" and
"configuration error"; "event and system logs" as collected data; the actions "restart overloaded service" and
"update configuration"; "action success probability" in the gate; the example "AMF overload" (the scored topology of
roadmap 6.3 has gNB, router, UPF and application nodes; AMF runs in the lab as an Open5GS service only). | Slide 7's
text names exactly the four fault kinds that are built (plus VNF degradation from roadmap 6.3), and roadmap 6.3 and
13.2 fix the five faults and five actions. A new fault class needs a simulator generator, a lab fault, knowledge-base
incidents, a catalogue action, re-training `gru_v2` and the lab model and re-running every held-out benchmark, which
replaces every reported number; roadmap section 23 freezes the scope. The exact steps are in docs/CONFORMANCE.md

**T101. (i) explain icons: one glossary, template live explainers, an optional labelled rephrase (Stage 11,
2026-12-07).** `frontend/src/explain/glossary.ts` is the single source of truth: 73 terms, each with a one-line
definition, why it matters here, and what it is in this project. One `InfoTip` component shows the (i) icon next to
labels and headings only (not inside table cells, apart from the six gate check names, which label their rows). The
popover is rendered in a portal with a fixed position, so opening it moves nothing. Enter, Space or a click opens it;
Esc (focus returns to the icon) or an outside click closes it, and only one is open at a time. The button's accessible
name comes from `title`, not `aria-label`, so existing `getByLabel("Fault type")` lookups still find only the form
field, and the "i" glyph is drawn in CSS so no label's text changes. Live explanations (`explain/live.ts`) are plain
templates over data the backend already returns: failing check and its numbers, top SHAP features, attention peak,
learned-edge parents, interval width against the 0.30 limit, blast radius against 4, confidence against 0.70, time to
breach. No new model or XAI method. The optional rephrase is `POST /api/explain/rephrase` (an API endpoint; the six
page routes are unchanged). It only runs on a button press when Ollama is selected and reachable, uses the reasoner's
URL, model and 90 s budget off the event loop, and accepts the reply only if it keeps every figure, adds none and adds
no forbidden claim (T17). Otherwise the template is kept with the labelled fallback. Widths: tested at 1440, 1280 and
1024 px. At 1000 px the existing narrow-window notice replaces the app (below 1024 px), so there is nothing to open. |
A presenter should not have to memorise terms; templates are deterministic and testable, and a model's wording is
never trusted with numbers


**T102. The rephrase freezes on the template it was sent and must keep its meaning words (final close-out,
2026-12-07).** Two real bugs, found by running the rephrase against the real qwen2.5:3b (`npm run e2e:explain-llm`,
results/explain_llm.json). (1) The diagnosis explainer's text refreshes while the model answers (SHAP and attention
arrive later), so a rephrase could appear next to newer numbers. The popover now shows the exact template sent
("When you pressed Rephrase"), plus a note when the live value has moved on. (2) The model kept "2.0%" but turned
"packet loss is already beyond its SLA limit" into "now at its SLA limit". Validation now also requires every word in
a short meaning list (not, no, beyond, below, above, wider, within, already, fails, escalated, permitted) that the
template uses. The warning reads "Local model text not used, showing template text." because the model may have
answered and been rejected, not been unavailable. Measured with the real model: diagnosis card rephrased in 17.7 s,
confidence in 3.4 s, the time-to-breach rewording rejected in 1.9 s; an injected changed figure was rejected in
3.4 s and an injected hang fell back after 90.4 s. | Matching numbers alone does not stop a rewording from flipping a
result; a rephrase must describe exactly the figures it was given

**T103. A stuck test fails loudly; check.py keeps Windows awake; the stall's cause is probable, not proven
(final close-out, 2026-12-07).** One `check.py` run in the Stage 11 session stalled in pytest for over an hour with
the CPU idle; no log of it was kept. Now: pytest-timeout (`timeout = 300`, `timeout_method = "thread"`, the method
that works on Windows) dumps every thread's stack and ends the run with the stuck test's name, and
`faulthandler_timeout = 290` prints the stacks first. This was checked with a deliberately hanging test: stopped after
3 s, exit 1, stack naming the test. `scripts/check.py` gives each step a wall-clock limit (pytest 1800 s, others
900 s), kills the process tree on expiry and reports FAIL. It also calls `SetThreadExecutionState` so Windows does
not idle into sleep or Modern Standby during the checks (not confirmed with `powercfg /requests`, which needs
administrator rights). The Windows System log shows Modern Standby periods of 19:36-19:39 and 19:58-20:08 inside the
Stage 11 session, in which Windows suspends desktop processes. The user also saw hangs around charging. In two full
runs after the change pytest passed (587 passed, 6 and 7 min) and neither stalled, so the cause is not proven. Separately,
check.py's "api types up to date" failed falsely when git had checked `generated.ts` out with CRLF; it now compares
without line endings. | A hang must name its test instead of costing an hour, and the most likely trigger (the
laptop going idle) is cheap to prevent

**T104. `mlp_checkpoint` is a reserved name, not a third working mechanism (2026-12-09; clarifies 1.6 and T7).** Only
`temporal_gru` and `heuristic_fallback` ever run or label a score; `mlp_checkpoint` stays in the `Mechanism` enum because
roadmap 8.4, T7 and the project rules name it as part of the API contract, but no such model exists and nothing produces
it. The glossary, README, MODEL.md and PROJECT_SOURCE.md now say so; the glossary entry had described it as a stored
checkpoint used when a sequence model is unavailable, which was wrong. The enum value was kept, not removed: removal
would change the contract the roadmap fixes, `openapi.json`, the generated TS types and two tests, for no change in
behaviour. | Docs and UI text must not imply a mechanism that never runs

**T105. A "How to read this graph" key inside the GraphRAG card (2026-12-09).** Six plain lines under "Most similar past
incidents" on the Diagnosis page explain the retrieved-context graph: the centre is the current incident; KB boxes are
written (synthetic) knowledge-base cases and LAB boxes real lab-session faults, with similarity 0 to 1 on each line;
symptoms top right with the direction the metric moved; topology neighbours bottom right (upstream, downstream, shared
or related) on teal dashed lines, while a grey dashed line to a past incident means graph expansion found it; the yellow
box is the action that resolved similar knowledge-base incidents, since lab incidents record no action; and it is
supporting evidence, not proof of cause. Each line was checked against `backend/app/diagnosis/graphrag.py` and
`RetrievedGraph.tsx`. The key fills existing empty space: card heights and the Safety gate position are unchanged at
1440 and 1280 px (`docs/evidence/graphrag-legend-*.png`). No new card, route or panel. | Presenters and readers can
interpret the graph without the code, and the text states only what the graph really encodes

**T106. A metric already past its SLA limit never reads "No breach projected" (2026-12-09; fixes a Forecast tab bug).**
In Demo B, router_1 packet loss showed 4.0% "now" against the 2.0% eMBB limit while the SLA row said "No breach
projected". The two used different estimates of the current value: "Now (fit)" is the recent trend fit, which after a
step is the latest sample, whereas `breached_now` used the robust breach fit (a Theil-Sen median over the last 24
samples), which still sits at the healthy level while only a few samples since the step are high. `breached_now` is now
also true when the value shown as now is at or beyond the limit, and `current_value` then reports that value; the row
reads "Already beyond the limit: now X, limit Y" and its (i) gives both numbers. `time_to_breach_s` is deliberately
unchanged, because `scripts/eval_forecast.py` reads only that field, so `results/forecast_eval.json` and the
time-to-breach figures on the Validation page stay identical and no benchmark was re-run. The flat +1/+3/+5 min
projections in that state are expected: a step inside the window is not a steady trend, so the projection is the
latest level (persistence). | The card must not contradict itself, and the fix must not move any reported result

**T107. The Intelligence > Uncertainty tab shows the score, interval and calibration windows only (2026-12-09; supersedes
the Uncertainty line of `docs/design/INTEGRATION_MAP.md`).** The tab had grown three coverage rows (measured coverage,
coverage by class, mean interval width) and a coverage-by-set table under them, which was too dense to present in the
demo. Those are removed from this one view: the tab keeps the header, mechanism and Calibrated badges, the 0-to-1 slider
with its band, and the rows Node scored, Point estimate, Interval and Calibration windows. The footnote now reads "Split
conformal interval for the window label (fault or not). A very narrow interval means the model is sharp on that set, not
that it is certain to be right. Not a guarantee. Measured coverage is on Validation > Offline benchmarks." When the lab
model is active it keeps one extra sentence, "Calibrated on real lab sessions, a small sample.", so that caveat is not
lost. Two items stay on purpose: the fault-coverage warning (shown only if fault-window coverage falls below 50%) and the
stale-calibration note, because both are honesty warnings. Nothing is deleted: the API still returns every calibration
field; the easy/hard/lab coverage stays on Validation > Offline benchmarks ("Empirical coverage at 90% target");
coverage by class and mean interval width stay in `results/model_eval.json`, `results/benchmarks.json`,
`results/lab_eval.json` and `/api/model`, but are no longer drawn anywhere in the UI. No backend, result, benchmark or
model file changed. The `coverage` glossary term stays (the glossary test requires it). Walkthrough Step 12 was
recaptured in its Demo B state and the PDF rebuilt. | A view a presenter can explain in one sentence, with every number
still recorded and the per-set coverage one click away Merged although `e2e:demo` fails: it fails identically on the
unchanged baseline (`save-before-uncertainty-trim`), where the local model's Demo B answer fails output validation and
the gate escalates on "Action valid" instead of "Blast radius 9 exceeds 4"; its checks of this change (Demo A pages,
the removed table absent everywhere) pass, so the failure predates this change and is outside its scope.
