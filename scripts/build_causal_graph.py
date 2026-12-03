"""Learn the NOTEARS metric graph from the train split (simulation) and the lab train sessions.

Run:  cd backend; uv run python ../scripts/build_causal_graph.py
Writes backend/models/causal/notears_{simulation,lab}.json. Deterministic (seed 42).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.causal.graph import build_causal_graph, save_causal_graph  # noqa: E402
from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.lab.dataset import load_split, window_arrays  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR  # noqa: E402
from app.ml.dataset import Arrays  # noqa: E402
from app.ml.metric_graph import graph_from_arrays, load_graph  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402


def show(g) -> None:
    print(f"\n== {g.data_set}: {g.method.data}, {g.method.rows} rows ==")
    for e in g.edges:
        print(
            f"  {e.cause_metric} -> {e.effect_metric}: w {e.weight:+.2f}, stability "
            f"{e.stability:.2f}, {e.slice_votes}/{e.slices_total} slices, "
            f"{'agrees' if e.in_correlation_graph else 'differs'}"
        )
    print(
        f"  acyclic {g.acyclic}; {g.agreement}/{len(g.edges)} edges also in the correlation graph "
        f"({g.correlation_edges} edges there); SHD {g.structural_distance}; "
        f"{len(g.unconfirmed)} unconfirmed"
    )


def main() -> None:
    topo = load_topology()
    scoring = load_scoring()
    slice_of = [n.slice_id for n in topo.nodes]

    train = Arrays.load(ROOT / "results" / "dataset" / "train.npz").usable()
    corr, _ = load_graph(DEFAULT_MODEL_DIR / "metric_graph.json")
    sim = build_causal_graph(
        train,
        slice_of,
        correlation_edges=[(e.cause, e.effect) for e in corr],
        data="simulator train split",
    )
    save_causal_graph(sim)
    show(sim)

    sessions = load_split(ROOT / "data" / "lab", "train", topo)
    if not sessions:
        print("\nNo lab train sessions; lab graph not built.")
        return
    lab = window_arrays(sessions, topo, scoring, DependencyGraph(topo)).usable()
    lab_corr = graph_from_arrays(lab, topo, scoring.heuristic.bad_direction)
    g = build_causal_graph(
        lab,
        slice_of,
        correlation_edges=[(e.cause, e.effect) for e in lab_corr],
        data=f"{len(sessions)} real lab train sessions",
        data_set="lab",
    )
    save_causal_graph(g)
    show(g)


if __name__ == "__main__":
    main()
