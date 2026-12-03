"""The learned metric graph: NOTEARS per slice and per fault context, with priors and voting (T83).

Rows are windows: the deviation of the window's last step from the node's quiet baseline, in the
signed direction (so a throughput drop is negative), squashed with asinh and standardised per run.
The older correlation-plus-priors graph (`ml/metric_graph.py`) is kept only as a comparison.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..detect.windows import FEATURES
from ..ml.dataset import FAULT_KINDS, Arrays
from ..schemas.causal import CausalEdge, CausalGraphResponse, CausalMethod, CausalRun
from ..schemas.common import utcnow
from ..schemas.graph import MetricRelationship
from ..settings import REPO_ROOT
from . import notears

CAUSAL_DIR = REPO_ROOT / "backend" / "models" / "causal"
BOOTSTRAPS = 200
CONTEXT_BOOTSTRAPS = 50
SEED = 42
STABILITY_LEVEL = 0.5
MIN_VOTES = 2

RESOURCE = ("cpu", "memory", "prb_utilization")  # causes of delay and loss, never their effect
SYMPTOM = ("latency_ms", "packet_loss", "throughput_mbps")

# Hard masks from the physics of the system (T83):
# 1. a delivery symptom cannot drive a resource: queueing delay, loss or a lower delivered rate do
#    not raise CPU, memory or radio blocks in this system;
# 2. delivered throughput is the end of the chain: it is what is left after delay and loss, so it
#    does not cause latency or loss.
FORBIDDEN: tuple[tuple[str, str], ...] = tuple((s, r) for s in SYMPTOM for r in RESOURCE) + (
    ("throughput_mbps", "latency_ms"),
    ("throughput_mbps", "packet_loss"),
)


def forbidden_indices() -> list[tuple[int, int]]:
    return [(FEATURES.index(a), FEATURES.index(b)) for a, b in FORBIDDEN]


def deviations(arrays: Arrays) -> np.ndarray:
    """(N, 6) signed asinh deviation of each window's last step; missing values become 0."""
    with np.errstate(invalid="ignore", divide="ignore"):
        z = (arrays.x[:, -1, :] - arrays.base_mean) / arrays.base_std
    return np.arcsinh(np.clip(np.nan_to_num(z, posinf=0.0, neginf=0.0), -50, 50))


def _name(i: int, j: int) -> str:
    return f"{FEATURES[i]} -> {FEATURES[j]}"


def _runs(
    groups: dict[str, np.ndarray], n_boot: int
) -> tuple[list[CausalRun], dict[str, notears.Stability]]:
    stab = {
        name: notears.bootstrap(
            notears.standardise(x), forbidden=forbidden_indices(), n_boot=n_boot, seed=SEED
        )
        for name, x in groups.items()
    }
    found = {
        name: {(int(i), int(j)) for i, j in np.argwhere(s.weights != 0)} for name, s in stab.items()
    }
    runs = []
    for name, edges in found.items():
        others = set().union(*(e for n, e in found.items() if n != name))
        runs.append(
            CausalRun(
                name=name,
                rows=len(groups[name]),
                edges_found=len(edges),
                agrees=len(edges & others),
                edges=sorted(_name(i, j) for i, j in edges),
            )
        )
    return runs, stab


def build_causal_graph(
    arrays: Arrays,
    slice_of_node: list[str],
    *,
    correlation_edges: list[tuple[str, str]],
    data: str,
    data_set: str = "simulation",
    n_boot: int = BOOTSTRAPS,
) -> CausalGraphResponse:
    x = deviations(arrays)
    slices = np.asarray(slice_of_node)[arrays.node]
    slice_groups = {s: x[slices == s] for s in sorted(set(slice_of_node)) if (slices == s).any()}
    slice_runs, stab = _runs(slice_groups, n_boot)

    healthy = arrays.y == 0
    contexts = {"healthy": x[healthy]}
    for k, kind in enumerate(FAULT_KINDS):
        contexts[kind] = x[(arrays.kind == k) & (arrays.y == 1)]
    context_runs, _ = _runs(
        {n: v for n, v in contexts.items() if len(v) >= 30}, min(n_boot, CONTEXT_BOOTSTRAPS)
    )

    # cross-slice voting: present and stable in at least MIN_VOTES slices
    d = len(FEATURES)
    voters: dict[tuple[int, int], list[str]] = {}
    seen: set[tuple[int, int]] = set()
    for name, s in stab.items():
        for i, j in np.argwhere((s.weights != 0) | (s.frequency >= STABILITY_LEVEL)):
            key = (int(i), int(j))
            seen.add(key)
            if s.weights[key] != 0 and s.frequency[key] >= STABILITY_LEVEL:
                voters.setdefault(key, []).append(name)
    weights = np.zeros((d, d))
    stability = np.zeros((d, d))
    for key in seen:
        names = voters.get(key) or [n for n, s in stab.items() if s.weights[key] != 0]
        weights[key] = np.mean([stab[n].weights[key] for n in names]) if names else 0.0
        # reported over all slices, not only the voting ones, so a kept edge can still show a
        # stability below the level (and is drawn faded) when one slice does not support it
        stability[key] = np.mean([s.frequency[key] for s in stab.values()])
    kept = np.zeros((d, d))
    for key, names in voters.items():
        if len(names) >= min(MIN_VOTES, len(stab)):
            kept[key] = weights[key]
    kept = notears.enforce_dag(kept, stability)

    corr = set(correlation_edges)

    def edge(i: int, j: int) -> CausalEdge:
        return CausalEdge(
            cause_metric=FEATURES[i],
            effect_metric=FEATURES[j],
            weight=round(float(weights[i, j]), 3),
            stability=round(float(stability[i, j]), 3),
            slice_votes=len(voters.get((i, j), [])),
            slices_total=len(stab),
            in_correlation_graph=(FEATURES[i], FEATURES[j]) in corr,
        )

    kept_keys = sorted(
        ((int(i), int(j)) for i, j in np.argwhere(kept != 0)),
        key=lambda k: (-stability[k], -abs(weights[k])),
    )
    unconfirmed = sorted(seen - set(kept_keys), key=lambda k: -stability[k])
    corr_matrix = np.zeros((d, d))
    for a, b in corr:
        corr_matrix[FEATURES.index(a), FEATURES.index(b)] = 1
    mine = {(FEATURES[i], FEATURES[j]) for i, j in kept_keys}
    return CausalGraphResponse(
        available=True,
        data_set=data_set,
        built_at=utcnow(),
        edges=[edge(*k) for k in kept_keys],
        unconfirmed=[edge(*k) for k in unconfirmed],
        slices=slice_runs,
        contexts=context_runs,
        acyclic=not notears.has_cycle(kept),
        agreement=len(mine & corr),
        correlation_edges=len(corr),
        correlation_only=sorted(f"{a} -> {b}" for a, b in corr - mine),
        structural_distance=notears.structural_hamming_distance(kept, corr_matrix),
        method=CausalMethod(
            lambda1=notears.LAMBDA1,
            threshold=notears.THRESHOLD,
            bootstraps=n_boot,
            seed=SEED,
            stability_level=STABILITY_LEVEL,
            min_slice_votes=MIN_VOTES,
            forbidden=[f"{a} -> {b}" for a, b in FORBIDDEN],
            data=data,
            rows=int(len(x)),
        ),
    )


def save_causal_graph(graph: CausalGraphResponse, directory: Path = CAUSAL_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"notears_{graph.data_set}.json"
    path.write_text(graph.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def load_causal_graph(data_set: str, directory: Path = CAUSAL_DIR) -> CausalGraphResponse:
    path = directory / f"notears_{data_set}.json"
    try:
        return CausalGraphResponse.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return CausalGraphResponse(
            available=False,
            data_set=data_set,
            reason=f"No NOTEARS graph for {data_set} data. Run scripts/build_causal_graph.py.",
        )


def relevant(graph: CausalGraphResponse, abnormal: set[str], limit: int = 4) -> list[CausalEdge]:
    """Kept edges touching the abnormal metrics: both ends abnormal first, then by stability."""
    touching = [e for e in graph.edges if {e.cause_metric, e.effect_metric} & abnormal]
    touching.sort(
        key=lambda e: (
            not (e.cause_metric in abnormal and e.effect_metric in abnormal),
            -e.stability,
            -abs(e.weight),
        )
    )
    return touching[:limit]


@lru_cache(maxsize=4)
def cached_causal_graph(data_set: str = "simulation") -> CausalGraphResponse:
    """The committed graph, read once. Rebuilding it needs an app restart."""
    return load_causal_graph(data_set)


def to_relationship(edge: CausalEdge) -> MetricRelationship:
    return MetricRelationship(
        cause_metric=edge.cause_metric,
        effect_metric=edge.effect_metric,
        strength=round(min(1.0, abs(edge.weight)), 3),
        slice_votes=edge.slice_votes,
        slices_total=edge.slices_total,
        weight=edge.weight,
        stability=edge.stability,
    )
