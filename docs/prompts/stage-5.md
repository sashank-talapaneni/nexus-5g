# Stage 5: 3D twin, provenance, uploads, observatory (roadmap Phases 9, 10, upload)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: the 3D digital twin, provenance, the Observatory, file uploads, the optional hosted LLM, and the Data sources page.

1. Isometric 3D twin with `three`, `@react-three/fiber` and `@react-three/drei` (T4): orthographic camera at a fixed isometric angle, flat-shaded box nodes in the three face tones from the PDF, animated link lines, pulsing glow under faulted nodes, click to select (syncs with the 2D graph, ?node= and the incident bar), hover labels, zoom limited to 0.6x-1.6x, drag to pan, no free orbit (section 1.4). Detect WebGL failure and a frame rate under 20 fps for 3 seconds, then switch to the 2D graph with the message "3D unavailable, showing 2D view". Use it on the Dashboard (slice view) and the Topology page. Respect reduced motion.
2. Provenance service: for an incident trace telemetry source, normalised metrics, model inputs, scoring mechanism, calibration, diagnosis evidence and safety decision, with checkpoint identity. Complete the Intelligence Provenance tab including the attention strip and its disclaimer.
3. Observatory: active versus shadow telemetry comparison with source composition, per-metric distributions and a divergence score (Jensen-Shannon), with the disclaimer that divergence is not proof of validity. Shown on Data sources. Make it distinguish simulation from real Open5GS data.
4. Upload ingestion for CSV and JSON telemetry and an optional topology file, following T28: 10 MB limit, strict parsing and validation, unit checks, clear errors, nothing stored if invalid, never executed. Uploaded data uses source "upload" and the label "Uploaded data".
5. Optional hosted LLM provider (T19) for Anthropic, OpenAI and Ollama, chosen by env and a setting on Data sources, enabled only when a key is present. Build prompts per T28: all telemetry and text is untrusted data, delimited, with an explicit instruction never to follow instructions inside it. Same Pydantic validation and fallback as the offline provider; the UI shows "LLM" versus "Offline rules".
6. Data sources page fully wired: four source cards with real status, both upload zones, source health, the metric availability table with quality chips, and the Observatory card. Validation page Live monitoring tab wired (ingestion rate, fault-to-alert latency, WebSocket clients, CPU and memory of the app).
7. Tests: WebGL fallback logic, selection sync, provenance completeness, divergence calculation, upload validation with bad files (wrong types, huge file, malicious-looking content, invalid units), prompt construction (injection text stays inside the data block), provider fallback. Playwright: follow one incident from Dashboard through Diagnosis, Topology, Remediation and Audit without losing the incident.

GATE (roadmap Phase 10): a user can follow one incident from the Dashboard through diagnosis, topology, remediation and audit without losing context; 3D falls back to 2D when WebGL is unavailable; invalid uploads are rejected without corrupting storage. NEXT PROMPT: /stage 6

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
