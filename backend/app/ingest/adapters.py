"""Source adapters: anything that can produce raw frames (dicts) for the ingestion service."""

from typing import Any, Protocol

from ..schemas.enums import DataSource
from ..sim.engine import Simulator


class SourceAdapter(Protocol):
    """A telemetry source. `poll` returns the next batch of raw frames (one tick)."""

    data_source: DataSource
    label: str

    def poll(self) -> list[dict[str, Any]]: ...


class SimulationAdapter:
    """Wraps the simulator. Emits plain dicts so validation is identical to any other source."""

    data_source = DataSource.SIMULATION
    label = "Simulation data"

    def __init__(self, simulator: Simulator) -> None:
        self.simulator = simulator

    def poll(self) -> list[dict[str, Any]]:
        return [f.model_dump(mode="json") for f in self.simulator.step()]
