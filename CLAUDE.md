# NEXUS-5G: instructions for Claude Code

Explainable 5G fault intelligence and safety-gated remediation (simulated). Course engineering project, **built from scratch** (no parent codebase). The user is a student: be clear, explain non-obvious choices in one or two sentences, keep changes small and reviewable.

## Read first, every session
1. `docs/DECISIONS.md` (locked UI and technical decisions; follow them, do not re-ask)
2. `docs/NEXUS-5G-roadmap.pdf` for scope and completion gates. Where it says "existing" or "retain", build fresh (decision T0)
3. `docs/PROGRESS.md` for the current stage and what is next

## How to work
- Build in the vertical-slice stages of `docs/PROGRESS.md`. Start each stage with a short plan (files, tests, interfaces) and wait for the user's OK on the first stage only; after that proceed unless blocked.
- Define interfaces first (Pydantic schemas in `backend/app/schemas/`, generated TS types), then implement behind them, so later stages can swap components without breaking the UI.
- A feature is finished only when it is integrated, visible in the UI where relevant, and tested. An endpoint returning JSON is not finished.
- Every work session ends with: tests run and passing, `docs/PROGRESS.md` updated, any new decision appended to `docs/DECISIONS.md` as the next `T<n>`.
- Ask the user only for decisions that cannot be undone and are not in `docs/DECISIONS.md`. Technical choices: decide, record, move on.
- Short-lived feature branches, small commits with imperative messages, never commit secrets.

## Non-negotiable rules (from the roadmap)
- Simulation is the default data source and the primary demo. Open5GS is optional (T20).
- Fallback or synthetic data is never labelled as live 5G telemetry.
- Every prediction shows its mechanism: `temporal_gru`, `mlp_checkpoint`, `heuristic_fallback`.
- LLM output is validated; the action must be in the approved catalogue; the LLM never executes anything.
- Remediation is simulated only. Never touch Open5GS config, routes or real resources.
- Do not claim future-fault prediction, guaranteed confidence intervals, causal proof or autonomous control. Approved wording is in decision T17.
- Missing metrics are `null` with a quality flag, never invented.
- Never build the removed features: Hopfield allocator, cloud export, contextual bandit, multi-round debate (T18).
- No real API keys in the repo; `.env.example` only.

## UI rules (summary; full spec in DECISIONS.md Part 1)
- Aurora glass look with tokens as CSS variables, Sora + JetBrains Mono, violet accent, rose = fault, amber = warning.
- Top pill nav with six sections; persistent incident bar; source label always visible.
- Blur only on hero cards (max 3 per screen). Dense pages use solid-translucent cards.
- 3D twin: orthographic fixed isometric camera, click to select, auto-fallback to the 2D topology.
- Every data component handles loading, empty, error and disconnected states.
- Respect `prefers-reduced-motion`.
- Visual reference: `docs/design/NEXUS-5G-screens.pdf` (all six pages, locked, see DECISIONS.md 1.9). Pass marks are in DECISIONS.md Part 4; cut order in Part 5.

## Commands (fill in during Stage 0 and keep current)
- Backend: `cd backend; uv run python -m app.main` (or `python scripts/dev.py` for everything); health at http://127.0.0.1:8000/api/health
- Frontend: `cd frontend; npm run dev` (http://127.0.0.1:5173); live e2e: `npm run e2e` (starts its own backend and Vite on spare ports; needs `npx playwright install chromium` once)
- Tests: `cd backend; uv run pytest`, `npm test`; everything: `python scripts/check.py`; lifecycle e2e: `cd frontend; npm run e2e:lifecycle`; Stage 5 flow e2e: `npm run e2e:follow`; Stage 6 e2e: `npm run e2e:open5gs`; recorded demo: `powershell -File scripts\lab\run_recorded.ps1`; real lab: `scripts\lab\up.ps1` / `status.ps1` / `check_lab.ps1` / `faults.ps1` / `capture.ps1` / `down.ps1` (docs/LAB_SETUP.md); lab model and eval (from `backend/`): `uv run python ../scripts/train_lab.py`, `eval_lab.py`; local reasoner: `powershell -ExecutionPolicy Bypass -File scripts\ollama.ps1`; reasoner benchmark (from `backend/`): `uv run python ../scripts/run_diag_benchmark.py`; full demo walkthrough (needs Ollama): `npm run e2e:demo`; demos: `uv run --project backend python scripts/demo.py demo_a|demo_b` (run frontend commands from PowerShell)
- Lint: `cd backend; uv run ruff check`
- DB migrations: `cd backend; uv run alembic upgrade head`
- Model: `python scripts/make_dataset.py` then `train_model.py` (from `backend/`, `uv run python ../scripts/...`); evals `eval_model.py`, `eval_forecast.py`; `SCORER=heuristic` forces the fallback
- Refresh API schema: `cd backend; uv run python scripts/export_openapi.py`
- Regenerate API types: `npm run gen:api`

## Done means
Reproduce an incident, explain every important decision the system makes, demonstrate a safe rejection, and back the results with evidence (roadmap section 23).

## Autonomy and verification protocol (overrides any earlier instruction to wait for approval)
- Never wait for my OK or ask questions. Write the plan to docs/plans/<stage>.md and build immediately. If something is undecided, choose the best option, record it as the next T<n> in docs/DECISIONS.md, and continue.
- Environment: Windows 11, PowerShell, native Windows commands (`uv run`, `npm`).
- First check `git log` and docs/PROGRESS.md and continue from there. Do not redo finished work.
- Match docs/design/NEXUS-5G-screens.pdf for all UI and compare against it visually.
- Prove it works: run tests, start the app, take Playwright screenshots for UI. Never claim something works unless you ran it. Never fake results.
- Commit after each working milestone. Do not push. No secrets.
- If low on context or at a usage limit, update docs/PROGRESS.md (done, in progress, next step, resume commands) and commit.
- Finish with a report of at most 10 lines: what works, test numbers, not done, next prompt.

## Scope rule
Everything in docs/NEXUS-5G-roadmap.pdf and docs/NEXUS-5G-EL-slides.pdf is in scope and must be built. The cut order in DECISIONS Part 5 is withdrawn. Never label required work as optional or future scope. New UI follows docs/design/INTEGRATION_MAP.md: no new routes, no stacked or floating panels.
