"""API and stream envelopes (T12, T38). Frames themselves are TelemetryFrame."""

from typing import Literal

from pydantic import Field

from .alert import Alert
from .audit import AuditDecision, AuditEvent
from .common import ApiModel, UtcDatetime
from .enums import DataSource
from .incident import Incident
from .prediction import Prediction
from .simulation import GroundTruth
from .telemetry import TelemetryFrame


class SimInfo(ApiModel):
    seed: int
    interval_s: float
    speed: float
    running: bool
    tick: int


class EngineInfo(ApiModel):
    """Detection status, so the UI can say 'warming up' instead of showing an invented score."""

    warming_up: bool
    scored_nodes: int
    total_nodes: int
    mechanism: str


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
    predictions: list[Prediction] = Field(default_factory=list)  # latest per scored node
    engine: EngineInfo | None = None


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


class PredictionsMessage(ApiModel):
    type: Literal["predictions"] = "predictions"
    seq: int
    timestamp: UtcDatetime
    predictions: list[Prediction]
    scored_nodes: int
    total_nodes: int


class AlertMessage(ApiModel):
    type: Literal["alert"] = "alert"
    event: Literal["raised", "upgraded", "cleared"]
    alert: Alert


class IncidentMessage(ApiModel):
    type: Literal["incident"] = "incident"
    event: Literal["opened", "updated", "resolved"]
    incident: Incident


class AlertsResponse(ApiModel):
    alerts: list[Alert]


class IncidentsResponse(ApiModel):
    incidents: list[Incident]


class AuditDecisionsResponse(ApiModel):
    decisions: list[AuditDecision]


class AuditEventsResponse(ApiModel):
    events: list[AuditEvent]


class AuditExport(ApiModel):
    """Everything in the audit trail, for the Export JSON button. Simulated remediation only."""

    exported_at: UtcDatetime
    source_label: str
    decisions: list[AuditDecision]
    events: list[AuditEvent]
