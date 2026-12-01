# Stage 3: diagnose, gate, simulate, audit (roadmap Phases 6 offline, 8, audit)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: the complete incident lifecycle end to end. After this stage Demo A and Demo B work through the UI.

1. Incident knowledge base config/incidents.json: 30 realistic, clearly synthetic incidents (5-6 per fault type) with title, fault category, description, affected component types, symptoms, known cause, corrective action. Retrieval with deterministic token-hashing embeddings and cosine similarity (T9); no FAISS.
2. GraphRAG context builder: affected node, neighbours, relationships, evidence; compact, never the whole network.
3. A DiagnosisProvider interface (T8) and the `offline` provider: deterministic diagnosis from fault category, abnormal metrics and retrieved incidents, labelled "Offline rules". Validate every provider output with Pydantic against the roadmap 11.3/11.4 fields; the action must be in the approved catalogue; malformed output falls back to the offline diagnosis and sets requires_human_review. The confidence value is labelled as not calibrated. Never execute anything from model output.
4. Action recommendation: map fault context to one of the 5 catalogue actions. Safety gate reading config/safety.yaml (T10): returns a result per constraint (confidence, risk class, blast radius, downtime, uncertainty, action validity) with value, limit, pass and reason; any failure means escalate. Blast radius is computed from the topology (nodes affected by the action), so Demo B arises naturally from a fault on the shared router fabric rather than a hardcoded flag. Explain this in docs/ARCHITECTURE.md.
5. Action simulator reading config/effects.yaml with explicit effect assumptions; produces before and after metrics, always labelled simulated, and never touches anything real.
6. Incident orchestrator linking prediction, graph context, diagnosis, decision and audit under one incident ID. Audit store: every decision records incident, action, diagnosis, constraints, decision, reason and timestamp.
7. API for all of the above; regenerate OpenAPI and frontend types.
8. Frontend: Diagnosis page fully wired, including the failed state (amber "Escalated to human review", names the failing check, hides the outcome card), the Audit page incident history and decisions table with filter and Export JSON, and the incident bar and Dashboard progress wired to real incident state.
9. Scenario files for Demo A (UPF congestion, permitted) and Demo B (shared-router fault, escalated) with expected outputs filled in. Add scripts/demo.py to replay a scenario.
10. Tests: retrieval, provider validation including malformed output, every safety constraint at, below and above its boundary (at least 4 violation cases per constraint and 8 valid cases), simulator, orchestrator, audit persistence. The golden-path test: inject UPF congestion and assert it ends in a stored audit record (pytest). A Playwright test of the same path through the UI, and one for Demo B.

GATE: Demo A and Demo B run end to end through the UI, the unsafe action is rejected with the exact reason, every decision is in the audit trail, and the golden-path test passes in CI. NEXT PROMPT: /stage 4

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
