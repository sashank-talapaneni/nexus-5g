# Stage 2: detect and localise (roadmap Phases 3 baseline and 5)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: baseline scoring, alerts, incidents, topology localisation and the Topology page.

1. Windowing service: per node and slice, chronological, 12-step windows, features in exactly this order: cpu, memory, latency_ms, packet_loss, throughput_mbps, prb_utilization. Define and test how missing values are handled.
2. A Scorer interface returning a Prediction (with mechanism). Implement (a) a threshold baseline used for evaluation only, and (b) the heuristic scorer with mechanism heuristic_fallback: weighted normalised deviation from a rolling baseline plus trend, weights in config/scoring.yaml.
3. Alert engine: configurable thresholds with hysteresis, de-duplication per node, persisted Alerts. An alert opens an Incident (INC-001, INC-002 ... per T13) with a lifecycle (open, diagnosing, resolved, escalated).
4. Topology service: load config/topology.json into a SQLite property graph; a bounded-hop neighbourhood query with dependency paths; localisation that ranks candidate source nodes by combining earliest anomaly onset, anomaly magnitude and graph position (upstream of other anomalous nodes), returning the ranked list with evidence. Keep "detected node" and "ranked source" as separate fields.
5. API: GET /api/incidents, /api/incidents/{id}, /api/nodes/{id}, /api/topology/neighbourhood?node=, plus WebSocket events for alerts and incidents. Regenerate the OpenAPI schema and frontend types.
6. Frontend: Dashboard hero, risk score, mechanism badge and alerts table wired to real data; the incident bar wired; the Topology page with a working 2D graph view (SVG) with node selection (?node= in the URL), the node detail panel, the neighbourhood table and the "why this node" panel. The 3D isometric toggle still shows the static twin until Stage 5.
7. Evaluation scripts scripts/eval_detection.py and scripts/eval_localisation.py run on held-out scenario seeds (never used while developing) and compare: threshold baseline versus heuristic, and the localisation method versus a "highest-risk node" baseline. Write the numbers, seeds and date to docs/EVALUATION_LOG.md. Localisation targets are in DECISIONS.md Part 4 (Top-1 at least 0.80, Top-3 at least 0.95, must beat the baseline); improve the method until they are met and report the true result.
8. Tests: window construction, scoring, hysteresis, ID consistency, neighbourhood correctness, localisation on known scenarios. Playwright: inject UPF congestion, see the alert, open Topology, see upf_1 and its neighbours.

GATE: injected UPF congestion raises an alert, creates INC-001 and highlights upf_1 with its dependency neighbours; ID tests pass; evaluation numbers recorded. NEXT PROMPT: /stage 3

RUN RULES (apply to this whole run)
- Environment: Windows 11, PowerShell, VS Code, Git for Windows, uv, Node 20. Everything must run natively on Windows. No bash-only scripts. Use `uv run ...` and `npm ...`. Playwright needs `npx playwright install chromium` once.
- Do not ask me questions or wait for approval. All decisions are in docs/DECISIONS.md. If something is truly undecided, choose the best option, add the next T<n> entry with a one-line reason, and continue. Stop only for a decision that cannot be undone and is not covered there.
- First check `git log` and docs/PROGRESS.md. If part of this work is already done, continue from there and do not redo it.
- Write your plan to docs/plans/<stage>.md (files, interfaces, tests), then build straight away. Do not wait for me to approve it.
- Follow docs/DECISIONS.md and docs/NEXUS-5G-roadmap.pdf. For any UI work, match docs/design/NEXUS-5G-screens.pdf: open the relevant page with the Read tool (pages parameter) and compare your result to it.
- Prove it works. Run the tests, start the app, and for UI take Playwright screenshots and actually look at them. Fix what fails. Never say something works unless you ran it.
- Never fake results. Benchmarks use held-out scenarios. If a pass mark in docs/DECISIONS.md Part 4 is missed, improve the system (never the test) and, if still missed, report the real number.
- Commit after each working milestone (small commits, imperative messages, no secrets, do not push). Never leave the repo broken.
- If you are running low on context or hit a usage limit, first update docs/PROGRESS.md (done, in progress, next step, exact commands to resume) and commit.
- When finished: update docs/PROGRESS.md (tick the stage only if its gate is met; add a session-log line), then reply in at most 10 lines: what works, test results with numbers, anything not done, and which prompt to run next.
