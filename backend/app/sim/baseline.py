"""Healthy behaviour: load-driven metrics with controlled, seeded variation.

Randomness comes from one `random.Random` per node, seeded from (seed, node id) and drawn in a
fixed order every tick, so frames depend only on seed, node and tick index (T11, T38).
"""

import math
import random
from dataclasses import dataclass

from ..schemas.enums import NodeType

METRIC_NAMES = ("cpu", "memory", "packet_loss", "prb_utilization", "latency_ms", "throughput_mbps")


@dataclass(frozen=True)
class NodeProfile:
    cpu: float
    memory: float
    prb: float
    latency_ms: float
    throughput_mbps: float
    packet_loss: float


PROFILES: dict[NodeType, NodeProfile] = {
    NodeType.GNB: NodeProfile(0.30, 0.40, 0.55, 8.0, 300.0, 0.002),
    NodeType.ROUTER: NodeProfile(0.25, 0.30, 0.45, 4.0, 800.0, 0.001),
    NodeType.UPF: NodeProfile(0.35, 0.45, 0.50, 10.0, 500.0, 0.002),
    NodeType.APP: NodeProfile(0.40, 0.50, 0.40, 15.0, 250.0, 0.001),
}

# Slice character: URLLC is fast and light, mMTC is slow and light, eMBB carries the most traffic.
SLICE_LATENCY = {"eMBB": 1.0, "URLLC": 0.4, "mMTC": 2.0}
SLICE_TRAFFIC = {"eMBB": 1.0, "URLLC": 0.5, "mMTC": 0.3}
SLICE_PHASE = {"eMBB": 0.0, "URLLC": 1.7, "mMTC": 3.1}
LOAD_PERIOD_S = 600.0


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class NodeBaseline:
    def __init__(
        self, seed: int, node_id: str, node_type: NodeType, slice_id: str, noise: float = 1.0
    ) -> None:
        self.noise = noise  # multiplies the measurement noise only (hard family), never the load
        self.rng = random.Random(f"{seed}|{node_id}")
        self.profile = PROFILES[node_type]
        self.slice_id = slice_id
        self.ar = 0.0  # slowly wandering load noise (AR(1))

    def sample(self, t_s: float) -> dict[str, float]:
        p = self.profile
        g = self.rng.gauss
        k = self.noise
        self.ar = 0.85 * self.ar + g(0.0, 0.025)
        wave = 0.12 * math.sin(2 * math.pi * t_s / LOAD_PERIOD_S + SLICE_PHASE[self.slice_id])
        load = clamp(1.0 + wave + self.ar, 0.6, 1.5)  # ~1 means typical traffic
        traffic = SLICE_TRAFFIC[self.slice_id]
        lat_scale = SLICE_LATENCY[self.slice_id]
        return {
            "cpu": clamp(p.cpu * load + k * g(0.0, 0.015), 0.0, 1.0),
            "memory": clamp(p.memory + 0.02 * math.sin(t_s / 900.0) + k * g(0.0, 0.005), 0.0, 1.0),
            "prb_utilization": clamp(p.prb * load + k * g(0.0, 0.02), 0.0, 1.0),
            "latency_ms": max(
                0.1, p.latency_ms * lat_scale * (1 + 0.5 * (load - 1)) * (1 + k * g(0.0, 0.05))
            ),
            "throughput_mbps": max(
                0.0, p.throughput_mbps * traffic * load * (1 + k * g(0.0, 0.03))
            ),
            "packet_loss": clamp(p.packet_loss * (1 + k * g(0.0, 0.3)), 0.0, 1.0),
        }
