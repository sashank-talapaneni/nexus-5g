"""Scenario files (scenarios/*.json): seed, injection schedule, placeholder expected outputs."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator

from ..config_loader import Topology
from ..schemas.common import SCENARIO_ID_RE, ApiModel, NodeIdStr
from ..schemas.enums import FaultType
from ..schemas.simulation import GroundTruth
from ..schemas.telemetry import TelemetryFrame
from ..settings import get_settings
from .clock import SIM_START
from .engine import Simulator


class ScenarioFault(ApiModel):
    fault_type: FaultType
    node_id: NodeIdStr
    severity: float = Field(ge=0.05, le=1.0)
    start_tick: int = Field(ge=0)
    duration_ticks: int = Field(ge=1)
    downstream_gain: float = Field(default=1.0, gt=0, le=5.0)


class Scenario(ApiModel):
    name: str = Field(pattern=r"^[a-z0-9_]+$")
    scenario_id: str
    seed: int = 42
    description: str
    ticks: int = Field(ge=1)
    faults: list[ScenarioFault] = Field(default_factory=list)
    # Placeholder: later stages (benchmarks) fill the expected detection and localisation outputs.
    expected: dict[str, Any] = Field(default_factory=dict)

    @field_validator("scenario_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not SCENARIO_ID_RE.match(v):
            raise ValueError("scenario_id must look like SCN-<name>-<seed> (T13)")
        return v


def scenarios_dir() -> Path:
    return get_settings().scenarios_dir


def load_scenario(path: Path) -> Scenario:
    s = Scenario.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if s.scenario_id != f"SCN-{s.name}-{s.seed}":
        raise ValueError(f"{path.name}: scenario_id must be SCN-{s.name}-{s.seed}")
    return s


def load_all(directory: Path | None = None) -> list[Scenario]:
    d = directory or scenarios_dir()
    return [load_scenario(p) for p in sorted(d.glob("*.json"))]


def load_by_name(name: str, directory: Path | None = None) -> Scenario:
    d = directory or scenarios_dir()
    return load_scenario(d / f"{name}.json")


def run_scenario(
    scenario: Scenario,
    topology: Topology,
    *,
    start: datetime = SIM_START,
    interval_s: float = 5.0,
) -> tuple[list[list[TelemetryFrame]], list[GroundTruth]]:
    """Replay a scenario. Returns frames per tick and the stored ground truth."""
    sim = Simulator(
        topology,
        seed=scenario.seed,
        interval_s=interval_s,
        start=start,
        scenario_id=scenario.scenario_id,
    )
    for f in scenario.faults:
        sim.inject(
            f.fault_type,
            f.node_id,
            f.severity,
            f.duration_ticks * interval_s,
            start_tick=f.start_tick,
            downstream_gain=f.downstream_gain,
            scenario_id=scenario.scenario_id,
        )
    ticks = [sim.step() for _ in range(scenario.ticks)]
    return ticks, sim.ground_truths
