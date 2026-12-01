# Stage 6: Open5GS integration (roadmap Phase 2)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: a credible real-5G data pathway that never blocks the demo (T20). Time-box the live lab; everything else here must be complete regardless of whether the lab works.

1. Prometheus adapter implementing the source-adapter interface, mapping Open5GS and UERANSIM metrics into the canonical schema with per-metric quality (measured, derived, substituted, unavailable). Document in docs/OPEN5GS_METRICS.md for every metric: source function or interface, exact query or derivation, unit, interval, direct or derived, and whether it is available. UPF throughput comes from the ogstun interface when direct values are missing, marked derived. gNB-oriented metrics are never described as physical radio measurements unless they are.
2. Recorded session: a capture tool that records a real session into fixtures/open5gs_session.jsonl (metrics, queries, timestamps), and a replay mode that streams it through the same adapter, labelled "Open5GS recorded session", never "live". If no real capture exists yet, generate a clearly marked placeholder fixture with the correct format and say so in the docs and the UI.
3. Failure handling: if Open5GS is unavailable the app offers to switch to simulation, visibly changes the label to amber, and never labels synthetic data as live 5G.
4. docs/LAB_SETUP.md: a step-by-step WSL2 guide (Open5GS core, MongoDB, a test subscriber, UERANSIM gNB and UE, traffic through the tunnel, Prometheus, how to confirm registration and PDU session), with every step as a copy-paste command, plus scripts/lab/*.ps1 and *.sh for the repeatable parts. Be explicit about what only the user can do on their machine.
5. Data sources page: Open5GS live and recorded cards with real status; Validation and audit shows which source each incident used.
6. Tests: mapping with sample Prometheus responses, quality flags, recorded replay equals expected frames, unavailable-source fallback and label, and the roadmap failure scenario "Open5GS disconnected".

GATE: recorded (and live, if the lab works) metrics appear in NEXUS-5G with correct labels and source detail; the fallback is visible; tests pass. NEXT PROMPT: /stage 7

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
