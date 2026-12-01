# Stage 0A: backend skeleton, contracts, CI

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: the backend skeleton, all API contracts, config files and CI. No frontend yet.

1. CLAUDE.md: (a) replace the sentence about waiting for the user's OK on the first stage with "write the plan to docs/plans/<stage>.md and proceed without waiting"; (b) append a section "Autonomy and verification protocol" containing the RUN RULES above verbatim; (c) fill in the Commands section as commands become real.
2. Repo layout per decision T1. Backend in backend/ with Python 3.11 via uv: pyproject.toml with pinned dependencies and lockfile (T29), FastAPI app backend/app/main.py with GET /api/health and a /ws stub, settings loaded from env using the keys in .env.example (T28: bind 127.0.0.1, CORS only for the local frontend), logging, SQLAlchemy 2 plus Alembic with an initial migration, Ruff, pytest.
3. Pydantic v2 schemas in backend/app/schemas/ (T31: include the optional fields now so later stages never change the API shape): TelemetryFrame (units per T5; each metric has a nullable value and a quality of measured, derived, substituted or unavailable per T6; UTC timestamps per T30; slice_id, node_id, node_type, source enum simulation|open5gs_live|open5gs_recorded|upload; optional ground-truth fault_label and fault_type), Prediction (score, mechanism enum temporal_gru|mlp_checkpoint|heuristic_fallback per T7, features, window info, model_id, optional conformal interval and calibration_status), Alert, Incident (id INC-### per T13, status, links to prediction, graph context, diagnosis, decision and audit), GraphContext, Diagnosis (the fields in roadmap section 11.3 plus provider label offline|llm and a confidence label saying it is not calibrated), SafetyCheck and SafetyResult (per-constraint name, value, limit, passed, reason), ActionSimulation (before, after, assumptions, simulated always true), AuditEvent, SourceStatus, Forecast, plus enums for the 5 fault types, the 5 catalogue actions (reroute_slice, scale_capacity, alternate_path, migrate_workload, low_latency_route) and risk classes (low, medium, high).
4. config/: topology.json (12 nodes: gnb, router, upf, app for each of 3 slices named eMBB, URLLC, mMTC, with edges; add links between the routers of different slices to form a shared router fabric, so a router fault naturally touches several slices), safety.yaml (values from T10), sla.yaml (per-slice latency, packet-loss and utilisation limits, with sensible values). Typed loaders that validate with Pydantic.
5. A script that exports the OpenAPI schema to backend/openapi.json.
6. scripts/dev.py (cross-platform: starts the backend, and the frontend if frontend/ exists, and prints the URLs) and scripts/check.py (runs ruff, pytest, and the frontend lint, test and build if present).
7. .github/workflows/ci.yml running scripts/check.py on push and pull request.
8. Tests: health endpoint, schema validation (valid, wrong units, null metrics with quality), config loading, topology integrity (edges reference real nodes, IDs follow T13, the shared router fabric exists).
9. A README.md stub with the quick start, and docs/ARCHITECTURE.md with the layer diagram from roadmap section 3 as text.

GATE: `uv run pytest` passes, `uv run ruff check` is clean, the backend starts, /api/health responds, backend/openapi.json exists, CI file is valid. NEXT PROMPT: /stage 0b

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
