"""Five fault generators (T26) and dependency propagation.

A fault is parameterised by node, severity and duration. Its intensity follows an envelope
(ramp up, hold, ramp down). Neighbours show only KPI symptoms (latency, loss, throughput), reduced
by `attenuation` per hop, scaled by direction, and delayed by `delay_ticks` per hop.
`downstream_gain` > 1 makes a downstream node look worse than the true source, which later
stages need to test honest localisation.
"""

from collections import deque
from dataclasses import dataclass

from ..config_loader import Topology
from ..schemas.enums import FaultType
from ..schemas.simulation import AffectedNode

RAMP_UP_TICKS = 3
RAMP_DOWN_TICKS = 2
SYMPTOM_METRICS = ("latency_ms", "packet_loss", "throughput_mbps")

# ("add", k): value + k * s   |   ("mul", k): value * (1 + k * s), k may be negative.
EFFECTS: dict[FaultType, dict[str, tuple[str, float]]] = {
    FaultType.CONGESTION: {
        "prb_utilization": ("add", 0.40),
        "latency_ms": ("mul", 3.0),
        "packet_loss": ("add", 0.05),
        "throughput_mbps": ("mul", -0.6),
        "cpu": ("add", 0.15),
    },
    FaultType.CPU_OVERLOAD: {
        "cpu": ("add", 0.55),
        "memory": ("add", 0.10),
        "latency_ms": ("mul", 1.5),
        "throughput_mbps": ("mul", -0.3),
    },
    FaultType.PACKET_LOSS: {
        "packet_loss": ("add", 0.12),
        "throughput_mbps": ("mul", -0.4),
        "latency_ms": ("mul", 0.3),
    },
    FaultType.VNF_DEGRADATION: {
        "memory": ("add", 0.35),
        "cpu": ("add", 0.20),
        "latency_ms": ("mul", 2.0),
        "throughput_mbps": ("mul", -0.45),
        "packet_loss": ("add", 0.02),
    },
    FaultType.LATENCY_SPIKE: {
        "latency_ms": ("mul", 6.0),
        "throughput_mbps": ("mul", -0.1),
    },
}

# Dependencies follow the traffic flow gnb -> router -> upf -> app. Symptoms travel further
# downstream than upstream (back-pressure is weaker); router fabric links are symmetric.
DOWNSTREAM_WEIGHT = 1.0
UPSTREAM_WEIGHT = 0.5


@dataclass(frozen=True)
class FaultSpec:
    kind: FaultType
    node_id: str
    severity: float
    start_tick: int
    duration_ticks: int
    scenario_id: str = ""
    downstream_gain: float = 1.0
    attenuation: float = 0.5
    delay_ticks: int = 1
    ramp_up_ticks: int = RAMP_UP_TICKS  # slow values make controlled gradual degradations (T54)

    def envelope(self, rel_tick: int) -> float:
        """0..1 intensity at `rel_tick` ticks after the start."""
        if rel_tick < 0 or rel_tick >= self.duration_ticks + RAMP_DOWN_TICKS:
            return 0.0
        up = min(1.0, (rel_tick + 1) / self.ramp_up_ticks)
        down = min(1.0, (self.duration_ticks + RAMP_DOWN_TICKS - rel_tick) / (RAMP_DOWN_TICKS + 1))
        return min(up, down)

    def active_at(self, tick: int) -> bool:
        """True while the fault itself is on (not during ramp-down)."""
        return 0 <= tick - self.start_tick < self.duration_ticks


def propagation(topology: Topology, spec: FaultSpec, interval_s: float) -> list[AffectedNode]:
    """Breadth-first spread from the source. Keeps the strongest path to each node."""
    best: dict[str, tuple[int, float]] = {spec.node_id: (0, 1.0)}
    queue: deque[str] = deque([spec.node_id])
    while queue:
        cur = queue.popleft()
        hops, factor = best[cur]
        for e in topology.edges:
            if e.source == cur:
                nxt, w = e.target, DOWNSTREAM_WEIGHT
            elif e.target == cur:
                nxt, w = e.source, UPSTREAM_WEIGHT
            else:
                continue
            if e.kind == "router_fabric":
                w = 1.0
            f = factor * spec.attenuation * w
            if nxt not in best or f > best[nxt][1] + 1e-12:
                best[nxt] = (hops + 1, f)
                queue.append(nxt)
    out = []
    for node_id, (hops, factor) in best.items():
        if hops > 0:
            factor *= spec.downstream_gain
        out.append(
            AffectedNode(
                node_id=node_id,
                hops=hops,
                factor=round(factor, 6),
                delay_s=hops * spec.delay_ticks * interval_s,
            )
        )
    out.sort(key=lambda a: (a.hops, a.node_id))
    return out


def apply_fault(metrics: dict[str, float], kind: FaultType, s: float, symptoms_only: bool) -> None:
    """Mutate `metrics` for intensity `s` (>= 0). Clamping happens once, afterwards."""
    if s <= 0:
        return
    for name, (op, k) in EFFECTS[kind].items():
        if symptoms_only and name not in SYMPTOM_METRICS:
            continue
        if op == "add":
            metrics[name] += k * s
        else:
            metrics[name] *= max(0.0, 1 + k * s)
