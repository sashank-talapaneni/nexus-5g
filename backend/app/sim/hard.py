"""The "hard" scenario family (Stage 8): the same simulator seen through worse measurements.

On top of the unchanged simulator it adds
  - 2x or 3x measurement noise,
  - bursts of missing values (null with quality "unavailable", never filled in),
  - a slow drift of each node's baseline over the run.
Slow onsets, overlapping faults and stronger downstream symptoms are scenario choices made in
`detect/evalkit.make_hard_scenarios`. It is still a simulator: harder than the easy family, but
not real.
"""

import random
from dataclasses import dataclass

from ..config_loader import Topology
from ..schemas.telemetry import Metric, TelemetryFrame, TelemetryMetrics
from .baseline import METRIC_NAMES, NodeBaseline
from .engine import FRACTIONS, Simulator

DRIFT_METRICS = ("cpu", "memory", "latency_ms", "prb_utilization")
MAX_BURST_METRICS = 3


@dataclass(frozen=True)
class HardProfile:
    noise: float = 2.0  # multiplier on measurement noise
    drift: float = 0.12  # largest relative change of a drifting metric by `drift_ticks`
    drift_ticks: int = 120
    burst_rate: float = 0.02  # chance per node and tick that a burst of missing values starts
    burst_min: int = 2
    burst_max: int = 6


class HardSimulator(Simulator):
    def __init__(
        self, topology: Topology, *, profile: HardProfile, seed: int = 42, **kwargs
    ) -> None:
        super().__init__(topology, seed=seed, **kwargs)
        self.profile = profile
        self._baselines = {
            n.id: NodeBaseline(seed, n.id, n.type, n.slice_id, noise=profile.noise)
            for n in topology.nodes
        }
        self._rng = {n.id: random.Random(f"hard|{seed}|{n.id}") for n in topology.nodes}
        self._drift = {
            node: {m: rng.uniform(-profile.drift, profile.drift) for m in DRIFT_METRICS}
            for node, rng in self._rng.items()
        }
        self._burst: dict[str, tuple[int, tuple[str, ...]]] = {}  # node -> (last tick, metrics)

    def step(self) -> list[TelemetryFrame]:
        t = self.tick
        return [self._degrade(f, t) for f in super().step()]

    def _degrade(self, frame: TelemetryFrame, t: int) -> TelemetryFrame:
        p, node = self.profile, frame.node_id
        rng = self._rng[node]
        end, lost = self._burst.get(node, (-1, ()))
        if t > end:
            lost = ()
            if rng.random() < p.burst_rate:
                end = t + rng.randint(p.burst_min, p.burst_max) - 1
                lost = tuple(rng.sample(METRIC_NAMES, rng.randint(1, MAX_BURST_METRICS)))
                self._burst[node] = (end, lost)
        progress = min(1.0, t / p.drift_ticks)
        metrics = {}
        for name in METRIC_NAMES:
            if name in lost:
                metrics[name] = Metric(value=None, quality="unavailable")
                continue
            v = getattr(frame.metrics, name).value
            v *= 1.0 + self._drift[node].get(name, 0.0) * progress
            if name in FRACTIONS:
                v = min(1.0, max(0.0, v))
            metrics[name] = Metric(value=round(v, 6), quality="measured")
        return frame.model_copy(update={"metrics": TelemetryMetrics(**metrics)})
