# Stage 2 plan: detect and localise

Decisions: T39-T43 (see DECISIONS.md). Gate: injected UPF congestion raises an alert, opens INC-001,
highlights `upf_1` and its dependency neighbours; ID tests pass; evaluation numbers recorded.

## Backend (backend/app)
- `detect/windows.py`: `Window` (12 x 6 float array in the fixed feature order, NaN = missing, never
  filled), `build_windows`, `sliding_windows`, `ffill_for_model` (explicit, model-only, never stored).
- `detect/scoring.py`: `Scorer` protocol -> `Prediction`; `ThresholdScorer` (evaluation only, SLA-style
  static limits); `HeuristicScorer` (mechanism `heuristic_fallback`: weighted normalised deviation from a
  rolling quiet baseline plus trend; weights in `config/scoring.yaml`); `NodeBaseline` (frozen while the
  node is anomalous).
- `detect/alerts.py`: `AlertEngine` (hysteresis: N ticks to raise, M to clear, per-node de-dup,
  warning -> fault upgrade in place) and `IncidentManager` (INC-001.., correlation by neighbourhood,
  lifecycle with allowed transitions, resolve when all alerts clear).
- `detect/localise.py`: ranks candidate source nodes from onset (sub-tick interpolated), magnitude,
  graph position and local-resource evidence; returns evidence strings. Detected node and ranked
  source are separate fields.
- `detect/engine.py`: `DetectionEngine.process_tick(frames)` is pure (no I/O) so evaluation scripts reuse it.
- `topology/graph.py` + migration 0003: SQLite property graph (graph_nodes, graph_edges), recursive-CTE
  bounded-hop neighbourhood with dependency paths.
- `schemas/detect.py` (+ additive fields on Alert, Incident, GraphNeighbour, StateResponse, enums).
- Runtime: persists alerts and incidents each tick, broadcasts `alert`, `incident`, `predictions` WS events;
  API: `/api/incidents`, `/api/incidents/{id}`, `/api/alerts`, `/api/nodes/{id}`,
  `/api/topology/neighbourhood?node=&hops=`.
- Scripts: `scripts/eval_detection.py`, `scripts/eval_localisation.py` (held-out seeds 9001+; `--dev` uses
  seeds 1-8 for tuning). Results appended to `docs/EVALUATION_LOG.md`.

## Frontend
- live store gets predictions, alerts, incidents; Dashboard hero risk + mechanism badge + alerts table
  from real data; IncidentBar wired; Topology page: 2D SVG graph (default), `?node=` selection,
  node detail panel, neighbourhood table, "why this node" panel; 3D toggle keeps the static twin.

## Tests
pytest: windows (order, NaN, gaps), scoring, hysteresis, ID consistency, lifecycle, graph neighbourhood
(CTE equals BFS), localisation on known scenarios, API + WS. Vitest for new components. Playwright e2e:
inject UPF congestion, alert appears, open Topology, `upf_1` and neighbours highlighted, screenshots.
