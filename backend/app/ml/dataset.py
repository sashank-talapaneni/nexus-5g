"""Labelled dataset from the simulator with scenario-level splits (T23, T51).

Every scenario is simulated once and belongs to exactly one split (splits are sets of seeds, and
a scenario's seed is derived from its split seed), so no window of a scenario ever appears in two
splits. For each node and tick where the detection engine has a full window and a ready baseline,
we record the raw window, the baseline statistics the engine had, and a label.

Label (per node window, read at the window's last tick) from the injected intensity
s = severity x envelope x propagation factor, which is the same number the simulator applies:
  1   s >= POSITIVE_S at the last tick (the node shows the fault or a propagated symptom)
  0   s < NEGATIVE_S at the last tick (clean now, even if the window still holds older fault
      samples: after a fault ends the score has to fall without waiting a full window)
 -1   in between (ramp edges): ambiguous, excluded from training and metrics
"""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np

from ..config_loader import ScoringConfig, Topology, load_scoring, load_topology
from ..detect.engine import DetectionEngine
from ..detect.evalkit import (
    INTERVAL_S,
    EvalScenario,
    build_simulator,
    make_hard_scenarios,
    make_scenarios,
)
from ..detect.windows import FEATURES, WINDOW_LENGTH, Window
from ..schemas.enums import FaultType
from ..sim.faults import FaultSpec
from ..topology.graph import DependencyGraph

POSITIVE_S = 0.25
NEGATIVE_S = 0.05
FAULT_KINDS = [k.value for k in FaultType]

SPLIT_SEEDS: dict[str, list[int]] = {
    "train": [101, 102, 103],
    "val": [104],
    "calibration": [105, 106],
    "test": [9001, 9002, 9003],  # the same held-out seeds as the Stage 2 evaluation (T43)
}
HEALTHY_PER_SEED = {"train": 3, "val": 3, "calibration": 3, "test": 1}
# Stage 8 hard family: its own seeds, named "hard_<split>"
HARD_SPLIT_SEEDS: dict[str, list[int]] = {
    "train": [20101, 20102, 20103],
    "val": [20104],
    "calibration": [20105, 20106],
    "test": [29001, 29002, 29003],
}


def split_scenarios(split: str, topology: Topology) -> list[EvalScenario]:
    if split.startswith("hard_"):
        name = split.removeprefix("hard_")
        return make_hard_scenarios(
            HARD_SPLIT_SEEDS[name], topology, healthy_per_seed=HEALTHY_PER_SEED[name]
        )
    return make_scenarios(SPLIT_SEEDS[split], topology, healthy_per_seed=HEALTHY_PER_SEED[split])


def intensities(sc: EvalScenario, topology: Topology, sim_ticks: int) -> np.ndarray:
    """(ticks, nodes) injected intensity per node and tick; zeros for a healthy scenario."""
    node_ids = [n.id for n in topology.nodes]
    out = np.zeros((sim_ticks, len(node_ids)))
    if not sc.fault:
        return out
    _, truths = build_simulator(sc, topology, f"SCN-data-{sc.seed}")
    for f, gt in zip(sc.faults, truths, strict=True):
        ramp = {} if f.get("ramp_up_ticks") is None else {"ramp_up_ticks": f["ramp_up_ticks"]}
        spec = FaultSpec(
            kind=FaultType(f["fault_type"]),
            node_id=f["node_id"],
            severity=f["severity"],
            start_tick=f["start_tick"],
            duration_ticks=f["duration_ticks"],
            **ramp,
        )
        for a in gt.affected_nodes:
            j = node_ids.index(a.node_id)
            for t in range(sim_ticks):
                rel = t - spec.start_tick - a.hops * spec.delay_ticks
                s = spec.severity * spec.envelope(rel) * a.factor
                out[t, j] = max(out[t, j], s)  # overlapping faults: the stronger one
    return out


def label_window(s_window: np.ndarray) -> int:
    """s_window: intensities of one node over the window's ticks (oldest first)."""
    if s_window[-1] >= POSITIVE_S:
        return 1
    if s_window[-1] < NEGATIVE_S:
        return 0
    return -1


@dataclass
class Arrays:
    x: np.ndarray  # (N, 12, 6) raw windows
    base_mean: np.ndarray  # (N, 6)
    base_std: np.ndarray  # (N, 6)
    y: np.ndarray  # (N,) 1 / 0 / -1
    node: np.ndarray  # (N,) index into topology.nodes
    scenario: np.ndarray  # (N,) index into the split's scenario list
    tick: np.ndarray  # (N,)
    kind: np.ndarray  # (N,) index into FAULT_KINDS, -1 for healthy scenarios

    def select(self, mask: np.ndarray) -> "Arrays":
        return Arrays(*(getattr(self, f)[mask] for f in self.__dataclass_fields__))

    def usable(self) -> "Arrays":
        return self.select(self.y >= 0)

    def save(self, path) -> None:
        np.savez_compressed(path, **{f: getattr(self, f) for f in self.__dataclass_fields__})

    @classmethod
    def load(cls, path) -> "Arrays":
        d = np.load(path)
        return cls(*(d[f] for f in cls.__dataclass_fields__))

    @classmethod
    def concat(cls, parts: list["Arrays"]) -> "Arrays":
        return cls(
            *(np.concatenate([getattr(p, f) for p in parts]) for f in cls.__dataclass_fields__)
        )


def generate_scenario(
    sc: EvalScenario,
    topology: Topology,
    cfg: ScoringConfig,
    graph: DependencyGraph,
    scenario_index: int,
    stride: int = 1,
) -> Arrays:
    node_ids = [n.id for n in topology.nodes]
    inten = intensities(sc, topology, sc.ticks)
    sim, _ = build_simulator(sc, topology, f"SCN-data-{sc.seed}")
    kind = FAULT_KINDS.index(sc.fault["fault_type"]) if sc.fault else -1
    rows: list[tuple] = []
    current = {"t": 0}

    def hook(node_id: str, window: Window, baseline) -> None:
        t = current["t"]
        if t % stride:
            return
        j = node_ids.index(node_id)
        lo = max(0, t - WINDOW_LENGTH + 1)
        y = label_window(inten[lo : t + 1, j])
        rows.append((window.values, baseline.mean, baseline.std, y, j, scenario_index, t, kind))

    engine = DetectionEngine(graph, cfg, interval_s=INTERVAL_S, window_hook=hook)
    for t in range(sc.ticks):
        current["t"] = t
        engine.process_tick(sim.step())
    if not rows:
        empty = np.zeros((0, WINDOW_LENGTH, len(FEATURES)), dtype=np.float32)
        z6 = np.zeros((0, len(FEATURES)))
        e = np.zeros(0, dtype=np.int64)
        return Arrays(empty, z6, z6.copy(), e.astype(np.int8), e, e.copy(), e.copy(), e.copy())
    return Arrays(
        x=np.stack([r[0] for r in rows]).astype(np.float32),
        base_mean=np.stack([r[1] for r in rows]),
        base_std=np.stack([r[2] for r in rows]),
        y=np.array([r[3] for r in rows], dtype=np.int8),
        node=np.array([r[4] for r in rows]),
        scenario=np.array([r[5] for r in rows]),
        tick=np.array([r[6] for r in rows]),
        kind=np.array([r[7] for r in rows]),
    )


_CTX: dict = {}


def _work(args: tuple[EvalScenario, int, int]) -> Arrays:
    sc, idx, stride = args
    if not _CTX:
        topo = load_topology()
        _CTX.update(topo=topo, cfg=load_scoring(), graph=DependencyGraph(topo))
    return generate_scenario(sc, _CTX["topo"], _CTX["cfg"], _CTX["graph"], idx, stride)


def generate_split(
    split: str, *, stride: int = 1, workers: int = 6
) -> tuple[Arrays, list[EvalScenario]]:
    topo = load_topology()
    scenarios = split_scenarios(split, topo)
    jobs = [(sc, i, stride) for i, sc in enumerate(scenarios)]
    if workers <= 1:
        parts = [_work(j) for j in jobs]
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            parts = list(pool.map(_work, jobs, chunksize=4))
    return Arrays.concat(parts), scenarios
