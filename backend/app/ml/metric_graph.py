"""Metric relationship graph: correlation constrained by directional priors (T23, T52).

Candidate edges come only from the prior list (CPU to latency to loss to throughput and a few
neighbours of that chain), so direction is an assumption we state, not something learned.
An edge survives when its correlation, measured on worsening-direction deviations, reaches
MIN_CORR in at least MIN_VOTES slices (cross-slice edge voting). Every edge is a plausible
relationship, never causal proof (T17).
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..detect.windows import FEATURES
from ..schemas.graph import MetricRelationship

PRIOR_EDGES: tuple[tuple[str, str], ...] = (
    ("prb_utilization", "cpu"),
    ("prb_utilization", "latency_ms"),
    ("cpu", "latency_ms"),
    ("memory", "cpu"),
    ("memory", "latency_ms"),
    ("latency_ms", "packet_loss"),
    ("packet_loss", "throughput_mbps"),
    ("latency_ms", "throughput_mbps"),
    ("cpu", "packet_loss"),
)
MIN_CORR = 0.20
MIN_VOTES = 2
NOTE = "plausible relationship (correlation within a directional prior), not causal proof"


@dataclass(frozen=True)
class MetricEdge:
    cause: str
    effect: str
    strength: float
    votes: int
    slices: int
    per_slice: dict[str, float]

    def to_schema(self) -> MetricRelationship:
        return MetricRelationship(
            cause_metric=self.cause,
            effect_metric=self.effect,
            strength=round(min(1.0, max(0.0, self.strength)), 3),
            note=NOTE,
            slice_votes=self.votes,
            slices_total=self.slices,
        )


def correlation(a: np.ndarray, b: np.ndarray) -> float:
    ok = ~(np.isnan(a) | np.isnan(b))
    if ok.sum() < 3 or np.std(a[ok]) < 1e-9 or np.std(b[ok]) < 1e-9:
        return 0.0
    return float(np.corrcoef(a[ok], b[ok])[0, 1])


def build_metric_graph(
    bad_z_by_slice: dict[str, np.ndarray],
    *,
    min_corr: float = MIN_CORR,
    min_votes: int = MIN_VOTES,
) -> list[MetricEdge]:
    """bad_z_by_slice: slice -> (N, 6) deviations in the worsening direction, FEATURES order."""
    idx = {m: i for i, m in enumerate(FEATURES)}
    edges = []
    for cause, effect in PRIOR_EDGES:
        per_slice = {
            s: correlation(z[:, idx[cause]], z[:, idx[effect]]) for s, z in bad_z_by_slice.items()
        }
        voters = {s: c for s, c in per_slice.items() if c >= min_corr}
        if len(voters) >= min_votes:
            edges.append(
                MetricEdge(
                    cause,
                    effect,
                    float(np.mean(list(voters.values()))),
                    len(voters),
                    len(bad_z_by_slice),
                    {s: round(c, 3) for s, c in per_slice.items()},
                )
            )
    edges.sort(key=lambda e: -e.strength)
    return edges


def save_graph(path: Path, edges: list[MetricEdge], meta: dict) -> None:
    doc = {
        **meta,
        "note": NOTE,
        "edges": [
            {
                "cause": e.cause,
                "effect": e.effect,
                "strength": e.strength,
                "votes": e.votes,
                "slices": e.slices,
                "per_slice": e.per_slice,
            }
            for e in edges
        ],
    }
    path.write_text(json.dumps(doc, indent=2))


def load_graph(path: Path) -> tuple[list[MetricEdge], dict]:
    doc = json.loads(path.read_text())
    edges = [
        MetricEdge(
            e["cause"], e["effect"], e["strength"], e["votes"], e["slices"], e.get("per_slice", {})
        )
        for e in doc["edges"]
    ]
    return edges, {k: v for k, v in doc.items() if k != "edges"}


def relevant_edges(edges: list[MetricEdge], abnormal: set[str]) -> list[MetricEdge]:
    """Edges whose endpoints are both abnormal first, then edges touching one abnormal metric."""
    both = [e for e in edges if e.cause in abnormal and e.effect in abnormal]
    one = [e for e in edges if e not in both and (e.cause in abnormal or e.effect in abnormal)]
    return both + one


def graph_from_arrays(arrays, topology, bad_direction: dict[str, int]) -> list[MetricEdge]:
    """Edges from dataset windows (the last row of each window against its baseline), per slice."""
    sign = np.array([bad_direction[m] for m in FEATURES], dtype=float)
    slice_of = np.array([n.slice_id for n in topology.nodes])
    with np.errstate(invalid="ignore", divide="ignore"):
        zlast = (arrays.x[:, -1, :] - arrays.base_mean) / arrays.base_std
    bad = np.clip(np.nan_to_num(zlast), -50, 50) * sign
    per_slice = {s: bad[slice_of[arrays.node] == s] for s in sorted(set(slice_of))}
    return build_metric_graph(per_slice)
