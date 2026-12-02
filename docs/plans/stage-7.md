# Stage 7 plan: prove and package

Essential first (1-8), commit, then optional (9-11) if capacity.

Files
- `backend/app/bench/safety.py`: case table (>= 4 violating cases per constraint, 12 valid) run through the real gate; exact expected failed-check sets.
- `backend/app/bench/diagnosis.py`: 30 held-out incidents (6 per fault type, seeds 9001+, severity/gain/node from a seeded RNG, never the KB text), run through the real engine, context builder, offline provider, gate; rubric = correct cause (fault + node), cited measurement, allowed action.
- `scripts/run_benchmarks.py`: runs localisation (GRU scorer, top-1/top-3 vs highest-risk), safety, diagnosis; merges detection from `results/model_eval.json`, forecast from `results/forecast_eval.json`, coverage; writes `results/benchmarks.json` with target, value and pass/fail per card.
- Backend `GET /api/benchmarks` serves that file (404-style "not run" state if missing); Audit page Offline tab reads it (8 cards, safety table, diagnosis table, localisation, ablation placeholder only when real).
- Tests: `backend/tests/test_stage7_failures.py` (section 16.2 rows), `test_bench.py` (safety 100%, diagnosis >= 0.80, bench file schema), vitest for the Audit tab.
- Docs: README, ARCHITECTURE, DATASET (exists, update), MODEL (exists), EVALUATION_REPORT, API, DEMO, COMPLETION.
