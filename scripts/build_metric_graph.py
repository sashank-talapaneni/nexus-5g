"""Rebuild only config of the metric graph from the saved train split (no retraining).

Run:  cd backend; uv run python ../scripts/build_metric_graph.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR  # noqa: E402
from app.ml.dataset import Arrays  # noqa: E402
from app.ml.metric_graph import graph_from_arrays, save_graph  # noqa: E402

train = Arrays.load(ROOT / "results" / "dataset" / "train.npz").usable()
topo = load_topology()
edges = graph_from_arrays(train, topo, load_scoring().heuristic.bad_direction)
save_graph(
    DEFAULT_MODEL_DIR / "metric_graph.json",
    edges,
    {
        "built_from": "train split",
        "windows": int(len(train.y)),
        "slices": sorted({n.slice_id for n in topo.nodes}),
    },
)
for e in edges:
    print(f"{e.cause} -> {e.effect}: strength {e.strength:.2f}, votes {e.votes}/{e.slices}")
