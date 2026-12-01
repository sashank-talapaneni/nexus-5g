# Independent audit of the current state (run after each stage)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: act as a strict reviewer who did not write this code. Verify, do not trust.

1. Read docs/PROGRESS.md, docs/DECISIONS.md (Parts 1, 4), the roadmap and the design PDF. List every stage ticked as done.
2. For each ticked stage: run the real tests, start the app (`uv run python scripts/dev.py`), exercise the gate from docs/PROGRESS.md yourself (use Playwright for UI), and check the UI against docs/design/NEXUS-5G-screens.pdf pages.
3. Check the non-negotiable rules in CLAUDE.md: no unlabelled fallback or simulated data, mechanism shown on every prediction, remediation only simulated, LLM output validated, no secrets committed (`git grep` for keys), no forbidden claims (T17) in UI text or docs, no removed features (T18).
4. Check numbers: every figure shown in the UI or docs from benchmarks must match docs/EVALUATION_LOG.md and the stored results files, and pass marks must be reported honestly.
5. Output a table: item, expected, actual, PASS or FAIL, evidence (command output, file, screenshot). Then fix every FAIL that is a defect, re-run, and commit. List anything you could not fix. Untick any stage in docs/PROGRESS.md whose gate is not actually met.
6. Finish in at most 12 lines: overall verdict (green or not), the failures fixed, the failures remaining, and the prompt to run next.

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
