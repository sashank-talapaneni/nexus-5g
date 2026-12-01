# Stage 0B: frontend shell and all six pages

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: the complete frontend shell with all six pages built to match the design PDF, on typed mock data. Stage 0 is finished when this is done.

1. frontend/ with Vite, React 18, TypeScript (strict), Tailwind CSS driven by the CSS-variable tokens in docs/DECISIONS.md section 1.2 (background blobs, glass and dense cards, colours, radii). Self-host Sora and JetBrains Mono through @fontsource. Respect prefers-reduced-motion and add a Reduce motion toggle (Zustand store).
2. `npm run gen:api` generates TypeScript types from backend/openapi.json with openapi-typescript. Commit the generated file and make CI fail if regenerating changes it (T3).
3. React Router with the six routes in section 1.1 (/, /topology, /diagnosis, /intelligence, /sources, /audit). Layout: top pill navigation, the source label in the header, and a persistent incident bar driven by the ?incident= URL parameter (it hides when there is no incident), content max width and padding per section 1.1, and a "best on a laptop or larger" notice under 1024px.
4. Shared components: GlassCard, DenseCard, StatusBadge/Chip, MetricTile, IncidentBar, Tabs, table styles, and DataState with loading skeleton, empty, error and disconnected states (section 1.7).
5. Build all six pages as the PDF shows them (docs/design/NEXUS-5G-screens.pdf pages 1-6, plus section 1.9 of DECISIONS.md), using typed mock fixtures in frontend/src/mocks/ typed with the generated API types wherever they exist. Draw the isometric twin as a static SVG component (cubes as in the PDF); Stage 5 replaces it with the real 3D scene. Intelligence tabs and Validation tabs must switch on the client. Also design the healthy state of the Dashboard (no incident): same visual style, "All systems nominal", incident bar hidden.
6. Vitest and React Testing Library: every page renders, DataState states, navigation, and the incident bar survives navigation and the URL parameter.
7. Playwright: install, then screenshot all six pages at 1440 x 1100 into docs/design/screenshots/. Look at each screenshot next to the matching PDF page and keep iterating on spacing, colours, labels and layout until they are close.
8. Update scripts/dev.py so it starts both apps and prints the URLs. Update README.md.

GATE: `npm run build` succeeds, tests pass, `uv run python scripts/dev.py` starts both apps, the six pages visibly match the PDF, and the incident bar persists across pages. NEXT PROMPT: /stage 1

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
