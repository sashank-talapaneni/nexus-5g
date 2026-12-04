from pydantic import Field

from .alert import Alert
from .audit import AuditEvent
from .common import ApiModel, IncidentIdStr, NodeIdStr, UtcDatetime
from .detect import Localisation
from .diagnosis import Diagnosis
from .enums import DataSource, FaultType, IncidentStatus, RiskClass
from .graph import GraphContext
from .prediction import Prediction
from .safety import ActionSimulation, SafetyResult


class Incident(ApiModel):
    id: IncidentIdStr
    status: IncidentStatus
    title: str
    opened_at: UtcDatetime
    closed_at: UtcDatetime | None = None
    node_id: NodeIdStr
    slice_id: str
    fault_type: FaultType | None = None
    risk: RiskClass | None = None
    source: DataSource
    alerts: list[Alert] = Field(default_factory=list)
    prediction: Prediction | None = None
    graph_context: GraphContext | None = None
    localisation: Localisation | None = None  # ranked sources, separate from the detected node
    peak_score: float | None = None
    diagnosis: Diagnosis | None = None
    safety_result: SafetyResult | None = None
    simulation: ActionSimulation | None = None
    audit: list[AuditEvent] = Field(default_factory=list)
    provisional_decision_id: str | None = None  # set until (and after) the re-check, T95
