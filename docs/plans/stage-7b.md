# Stage 7b plan: ablations, performance, coverage, clean clone

Files
- `scripts/run_ablations.py` -> `results/ablations.json` (a GRU vs heuristic read from model_eval.json; b topology context off; c retrieved incidents off; d safety gate off). Held-out seeds 9101+ (diagnosis bench cases) and the 40 safety cases.
- `scripts/run_performance.py` -> `results/performance.json` (>=5 runs; median, p95; environment). Starts its own backend on a spare port and drives HTTP/WS.
- `pytest-cov` via `uv add --dev`; coverage table in EVALUATION_REPORT; extra tests for real gaps.
- Playwright `e2e:latency` records UI update latency into results/performance.json; `e2e:demo` walks Demo A, B (and C on offline fallback) across six pages.
- API `GET /api/ablations`, `GET /api/performance`; Validation page: Ablations tab, Live monitoring numbers, no "Not measured".
- Forecast per-horizon table + time-to-breach + abrupt caveat in report and Intelligence Forecast tab (verify present).
- Pluralise upload message ("1 node"/"2 nodes") with a test.
- `scripts/clean_clone_test.ps1` + `scripts/clean_clone_test.py`: clone HEAD to temp, README steps only, Demo A, audit record asserted.
Tests: pytest for ablation helpers, pluralisation, API endpoints; vitest for the tabs; e2e.
