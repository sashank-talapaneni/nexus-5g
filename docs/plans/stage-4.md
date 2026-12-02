# Stage 4 plan: real intelligence

Files: `backend/app/ml/` (features, model, dataset, artifacts, calibration, scorer, metric_graph, aux_rf, forecast, service), schemas `model.py` and `explain.py`, additive fields on forecast/graph/enums, API `/api/model`, `/api/metric-graph`, `/api/incidents/{id}/explanation`, `/api/forecast/{node}`, scripts `make_dataset.py`, `train_model.py`, `eval_model.py`, `eval_forecast.py`, `build_metric_graph.py`, docs `DATASET.md`, `MODEL.md`.
Interfaces: GRU behind the existing `Scorer` protocol; engine falls back to the heuristic per window; runtime picks `auto` or `heuristic`.
Frontend: generated types, Intelligence page on real data, interval and calibration chips on Dashboard, Diagnosis and the incident bar.
Tests: `tests/test_ml_core.py` (preprocessing, scaler, loader and fallback, calibration, graph, forecast time handling), `tests/test_ml_live.py` (live GRU, missing checkpoint, missing calibration labels, explanation, forecast), `frontend/src/test/stage4.test.tsx`, Playwright e2e extended.
