# Stage 1: data pipeline (roadmap Phase 1)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: simulator, storage, ingestion, streaming and a live Dashboard.

1. Simulator in backend/app/sim/: 3 slices x 4 nodes from config/topology.json, its own clock (T30), 5 second interval, seeded randomness (default seed 42), metrics in the canonical units (T5). Baseline behaviour has controlled variation in resource use, traffic, latency and throughput. Five fault generators in faults.py (congestion, cpu_overload, packet_loss, vnf_degradation, latency_spike), each parameterised by node, severity and duration. Faults propagate along dependencies with attenuation and delay, so neighbours show symptoms too. Include at least one scenario kind where a downstream node looks worse than the true source (needed later for honest localisation). Ground truth (initiating node, fault type, injection time, scenario ID `SCN-<name>-<seed>`) is stored with every run (T26).
2. scenarios/*.json: at least 12 scenarios (normal, each fault type twice, a shared-router fault) with seed, injection schedule and a placeholder for expected outputs, plus a loader.
3. Storage with SQLAlchemy and Alembic (SQLite, WAL): telemetry_frames, ground_truth, alerts, topology, incidents, diagnoses, audit_events. Create all tables now even though later stages fill them.
4. Ingestion service: validates timestamps, IDs, numeric values, units and missing fields; missing becomes null with a quality flag, never an invented value; rejects bad frames with a stored reason; persists good ones. Define a source-adapter interface and implement the simulation adapter.
5. Background collector loop with a configurable interval and a speed multiplier so tests never really sleep.
6. API: GET /api/state?since=, GET /api/telemetry (node, slice, time filters), GET /api/topology, POST /api/sim/inject, POST /api/sim/clear, GET /api/sources/status, and a /ws WebSocket that broadcasts frames and events. Export the OpenAPI schema again and regenerate the frontend types.
7. Frontend Dashboard wired to live data with a typed API client (TanStack Query) and a WebSocket hook that reconnects automatically and then catches up over HTTP. Slice cards, the live telemetry chart with units and source in its subtitle, a working fault-injection panel (inject and clear, simulation mode only), the source label, and DataState everywhere. The hero shows "All systems nominal" when there is no incident; the risk score arrives in Stage 2, so show the telemetry values and leave the risk area labelled "not scored yet" until then. Other pages keep their mocks.
8. Tests: same seed gives identical frames (compare a hash), each fault changes the right metrics in the right direction, propagation to neighbours, ingestion validation (wrong units, missing values become null with quality), storage round trip, WebSocket broadcast and reconnect recovery, API tests. Playwright: inject a fault from the Dashboard and see the telemetry change.

GATE (roadmap Phase 1): normal data and injected faults are stored, retrieved and streamed; seeded runs reproduce exactly; the UI recovers after a disconnect. NEXT PROMPT: /stage 2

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
