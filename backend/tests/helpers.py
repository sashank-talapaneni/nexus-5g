"""Shared test builders for the Stage 2 detection tests."""

from datetime import UTC, datetime, timedelta

from app.config_loader import load_scoring, load_topology
from app.detect.engine import DetectionEngine
from app.schemas.enums import FaultType, Mechanism
from app.schemas.prediction import Prediction
from app.sim.engine import Simulator
from app.topology.graph import DependencyGraph

T0 = datetime(2026, 1, 1, tzinfo=UTC)
TOPOLOGY = load_topology()
SCORING = load_scoring()
GRAPH = DependencyGraph(TOPOLOGY)


def make_sim(seed: int = 42) -> Simulator:
    return Simulator(TOPOLOGY, seed=seed, interval_s=5.0, start=T0)


def make_engine() -> DetectionEngine:
    return DetectionEngine(GRAPH, SCORING, interval_s=5.0)


def run_ticks(sim: Simulator, engine: DetectionEngine, n: int):
    """Advance both and return every TickResult."""
    return [engine.process_tick(sim.step()) for _ in range(n)]


def warm(seed: int = 42, ticks: int = 40) -> tuple[Simulator, DetectionEngine]:
    sim, engine = make_sim(seed), make_engine()
    run_ticks(sim, engine, ticks)
    return sim, engine


def inject(sim: Simulator, kind: str, node: str, severity: float = 0.8, ticks: int = 60, **kw):
    return sim.inject(FaultType(kind), node, severity, ticks * 5.0, **kw)


def pred(node: str, score: float, t: int = 0, slice_id: str = "eMBB") -> Prediction:
    return Prediction(
        node_id=node,
        slice_id=slice_id,
        timestamp=T0 + timedelta(seconds=5 * t),
        score=score,
        mechanism=Mechanism.HEURISTIC_FALLBACK,
    )
