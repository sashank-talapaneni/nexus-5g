"""Deterministic simulator: 12 nodes, own clock, seeded, five injectable faults."""

import hashlib
import json
from datetime import datetime

from ..config_loader import Topology
from ..schemas.enums import DataSource, FaultType
from ..schemas.simulation import GroundTruth
from ..schemas.telemetry import Metric, TelemetryFrame, TelemetryMetrics
from .baseline import METRIC_NAMES, NodeBaseline, clamp
from .clock import SIM_START, SimClock
from .faults import FaultSpec, apply_fault, propagation

FRACTIONS = ("cpu", "memory", "packet_loss", "prb_utilization")


class Simulator:
    def __init__(
        self,
        topology: Topology,
        seed: int = 42,
        interval_s: float = 5.0,
        start: datetime = SIM_START,
        scenario_id: str | None = None,
    ) -> None:
        self.topology = topology
        self.seed = seed
        self.interval_s = interval_s
        self.scenario_id = scenario_id
        self.clock = SimClock(start, interval_s)
        self._baselines = {
            n.id: NodeBaseline(seed, n.id, n.type, n.slice_id) for n in topology.nodes
        }
        self._faults: list[tuple[FaultSpec, GroundTruth, dict[str, tuple[int, float]]]] = []
        self.ground_truths: list[GroundTruth] = []

    @property
    def tick(self) -> int:
        return self.clock.tick

    # ---- faults -------------------------------------------------------------------------
    def inject(
        self,
        kind: FaultType,
        node_id: str,
        severity: float,
        duration_s: float,
        *,
        start_tick: int | None = None,
        downstream_gain: float = 1.0,
        scenario_id: str | None = None,
        ramp_up_ticks: int | None = None,
    ) -> GroundTruth:
        node = next((n for n in self.topology.nodes if n.id == node_id), None)
        if node is None:
            raise ValueError(f"unknown node {node_id!r}")
        start = self.tick if start_tick is None else start_tick
        duration_ticks = max(1, round(duration_s / self.interval_s))
        sid = scenario_id or f"SCN-manual_{kind.value}-{self.seed}"
        spec = FaultSpec(
            kind=kind,
            node_id=node_id,
            severity=severity,
            start_tick=start,
            duration_ticks=duration_ticks,
            scenario_id=sid,
            downstream_gain=downstream_gain,
            **({} if ramp_up_ticks is None else {"ramp_up_ticks": ramp_up_ticks}),
        )
        affected = propagation(self.topology, spec, self.interval_s)
        gt = GroundTruth(
            scenario_id=sid,
            fault_type=kind,
            node_id=node_id,
            slice_id=node.slice_id,
            severity=severity,
            injected_at=self.clock.time_at(start),
            duration_s=duration_ticks * self.interval_s,
            ends_at=self.clock.time_at(start + duration_ticks),
            downstream_gain=downstream_gain,
            seed=self.seed,
            affected_nodes=affected,
        )
        lookup = {a.node_id: (a.hops, a.factor) for a in affected}
        self._faults.append((spec, gt, lookup))
        self.ground_truths.append(gt)
        return gt

    def clear(self) -> list[GroundTruth]:
        """Stop all faults now. Returns the ground-truth rows that were still running."""
        now = self.clock.now()
        cleared = []
        for spec, gt, _ in self._faults:
            if gt.cleared_at is None and self.tick < spec.start_tick + spec.duration_ticks:
                gt.cleared_at = now
                cleared.append(gt)
        self._faults = []
        return cleared

    def active_faults(self) -> list[GroundTruth]:
        t = self.tick
        return [gt for spec, gt, _ in self._faults if spec.active_at(t)]

    # ---- stepping -----------------------------------------------------------------------
    def step(self) -> list[TelemetryFrame]:
        t = self.tick
        ts = self.clock.now()
        t_s = t * self.interval_s
        frames: list[TelemetryFrame] = []
        for node in self.topology.nodes:
            m = self._baselines[node.id].sample(t_s)
            is_source_active = False
            scenario_id = self.scenario_id
            fault_type: FaultType | None = None
            for spec, _gt, lookup in self._faults:
                if node.id not in lookup:
                    continue
                hops, factor = lookup[node.id]
                rel = t - spec.start_tick - hops * spec.delay_ticks
                s = spec.severity * spec.envelope(rel) * factor
                apply_fault(m, spec.kind, s, symptoms_only=hops > 0)
                if hops == 0 and spec.active_at(t):
                    is_source_active = True
                    fault_type = spec.kind
                    scenario_id = spec.scenario_id
            for name in FRACTIONS:
                m[name] = clamp(m[name], 0.0, 1.0)
            metrics = TelemetryMetrics(
                **{
                    name: Metric(value=round(m[name], 6), quality="measured")
                    for name in METRIC_NAMES
                }
            )
            frames.append(
                TelemetryFrame(
                    timestamp=ts,
                    slice_id=node.slice_id,
                    node_id=node.id,
                    node_type=node.type,
                    source=DataSource.SIMULATION,
                    metrics=metrics,
                    fault_label=is_source_active,
                    fault_type=fault_type,
                    scenario_id=scenario_id,
                )
            )
        self.clock.advance()
        return frames


def frames_hash(frames: list[TelemetryFrame]) -> str:
    """SHA-256 of the canonical JSON of the frames. Equal hashes mean identical runs."""
    doc = [f.model_dump(mode="json") for f in frames]
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode("utf-8")).hexdigest()
