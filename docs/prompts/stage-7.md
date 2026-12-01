# Stage 7: prove and package (roadmap Phases 11 and 12)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: evidence and packaging. Do the essential items 1-8 first and commit; do the optional items 9-11 only after, if you have capacity.

ESSENTIAL
1. Integration and failure tests for every row of the roadmap section 16.2 table (normal network, UPF congestion, CPU overload, missing checkpoint, LLM unavailable, missing calibration labels, unsafe action, Open5GS disconnected, invalid upload, browser reconnect). All must pass in CI.
2. Detection benchmark (precision, recall, F1, ROC-AUC, FPR, inference latency, per fault type) versus both baselines, on held-out scenarios.
3. Localisation benchmark (Top-1, Top-3) versus the highest-risk-node baseline.
4. Safety-gate benchmark: at least 4 violating cases per constraint and 8 valid cases, with a table of results.
5. Diagnosis benchmark: 30 labelled incidents held out from the knowledge base, scored with a written rubric (correct cause, relevant measurements cited, allowed action), reported for the offline provider.
6. Wire all results into the Validation and audit page (Offline benchmarks tab) with the real numbers, the Part 4 targets and pass or fail. Remove the sample numbers.
7. Docs: README (install, configuration, run, features, demo steps), docs/ARCHITECTURE.md, docs/DATASET.md, docs/MODEL.md, docs/EVALUATION_REPORT.md (method, baselines, results, limitations, with measured results kept separate from simulated outcomes, and the claims in T17), docs/API.md (from OpenAPI with sample requests), docs/DEMO.md (Demos A, B and C with exact steps and expected outputs, plus an offline fallback demo).
8. docs/COMPLETION.md mapping every item of the roadmap section 22 checklist to concrete evidence (a test name, a file, a screenshot or a number). Mark an item done only if you verified it.
OPTIONAL (only after 1-8 are committed)
9. Ablations: GRU versus heuristic, retrieval with versus without topology context, diagnosis with versus without retrieved incidents, gated versus ungated recommendations.
10. Forecast benchmark by horizon and system performance (ingestion throughput, fault-to-alert time, diagnostic latency, end-to-end time, CPU and memory), with repeated runs and the test environment stated.
11. A final clean-clone test: clone the repo to a new folder, follow only the README, and confirm Demo A reproduces. Fix any undocumented step.

GATE (roadmap Phases 11 and 12): the full suite passes, major claims are backed by reproducible results, a fresh clone reproduces Demo A from the README. NEXT STEP: run /audit.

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
