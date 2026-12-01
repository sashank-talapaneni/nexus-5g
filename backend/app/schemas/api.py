"""API and stream envelopes (T12, T38). Frames themselves are TelemetryFrame."""

from typing import Literal

from pydantic import Field

from .common import ApiModel, UtcDatetime
from .enums import DataSource
from .simulation import GroundTruth
from .telemetry import TelemetryFrame


class SimInfo(ApiModel):
    seed: int
    interval_s: float
    speed: float
    running: bool
    tick: int


class StateResponse(ApiModel):
    server_time: UtcDatetime
    source: DataSource
    source_label: str
    fallback_active: bool = False  # true would mean the data is NOT live telemetry
    seq: int  # number of ticks ingested since the server started
    latest_timestamp: UtcDatetime | None = None
    frames: list[TelemetryFrame]
    active_faults: list[GroundTruth] = Field(default_factory=list)
    sim: SimInfo | None = None  # only in simulation mode


class TelemetryResponse(ApiModel):
    frames: list[TelemetryFrame]
    limit: int
    truncated: bool


class HelloMessage(ApiModel):
    type: Literal["hello"] = "hello"
    seq: int
    latest_timestamp: UtcDatetime | None = None
    source: DataSource
    source_label: str


class FramesMessage(ApiModel):
    type: Literal["frames"] = "frames"
    seq: int
    timestamp: UtcDatetime
    frames: list[TelemetryFrame]


class EventMessage(ApiModel):
    type: Literal["event"] = "event"
    event: Literal["fault_injected", "faults_cleared"]
    timestamp: UtcDatetime
    ground_truth: GroundTruth | None = None
    cleared: int | None = None
