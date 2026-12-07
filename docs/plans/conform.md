# Plan: conformance audit (docs/prompts/conform.md), 2026-12-07

Saved as `save-before-conform` on `738e6b5` (tree clean).

## Steps
1. Extract every requirement: slides 3-15 (introduction, problem, objectives 1-5, Phase 1-5, methodology figure, novelty, outcomes, conclusion) and the roadmap (1.3 scope, 1.4 success criteria, 2.2 objectives, phase gates 0-12, 16.2 failure rows, 19 demos, 20 deliverables, 22 checklist of 35).
2. Gather evidence by running: `python scripts/check.py`; Playwright `e2e`, `e2e:lifecycle`, `e2e:follow`, `e2e:open5gs`, `e2e:validation`, `e2e:latency`, `e2e:demo` (local model; run last, one heavy job at a time, since this laptop froze twice under model load); `scripts/dev.py` walkthrough with screenshots of every page and tab, compared with `docs/design/NEXUS-5G-screens.pdf` and the addendum PDF.
   - Demo A source: WSL is stopped, so the recorded real capture (`scripts/lab/run_recorded.ps1` path, `e2e:open5gs`), not the live lab.
3. Honesty sweep: UI labels, `results/*.json` against EVALUATION_REPORT and EVALUATION_LOG, T17 wording, no "live" on simulation.
4. Write `docs/CONFORMANCE.md` (source, requirement, evidence, PASS/FAIL) plus an integration section (INTEGRATION_MAP rules and demo story).
5. Fix every real FAIL, with a test; re-run. Missed measured pass marks are reported with true values, not changed.
6. Update COMPLETION, PROGRESS; commit; `git tag -f save-after-conform`.

## Interfaces and tests
No new interfaces planned; any fix adds a pytest or vitest case beside the code it changes.
