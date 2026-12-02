"""Detection and localisation contract (Stage 2). Detected node and ranked source stay separate."""

from pydantic import Field

from .common import ApiModel, NodeIdStr, UtcDatetime
from .enums import IncidentStatus, NodeType, RiskClass
from .graph import GraphNeighbour
from .prediction import Prediction
from .telemetry import TelemetryMetrics


class RankedCandidate(ApiModel):
    rank: int = Field(ge=1)
    node_id: NodeIdStr
    score: float = Field(ge=0, le=1)  # combined ranking score, not a probability
    onset: UtcDatetime | None = None  # interpolated time the node crossed the onset score
    onset_lag_s: float | None = None  # seconds after the earliest onset among candidates
    peak_risk: float = Field(ge=0, le=1)
    components: dict[str, float] = Field(default_factory=dict)  # onset, magnitude, position, ...
    evidence: list[str] = Field(default_factory=list)


class Localisation(ApiModel):
    detected_node: NodeIdStr  # where the first alert fired
    computed_at: UtcDatetime
    anomalous_nodes: list[NodeIdStr] = Field(default_factory=list)
    ranked: list[RankedCandidate] = Field(default_factory=list)
    method: str = "onset+magnitude+position+local_resource"

    @property
    def top(self) -> str | None:
        return self.ranked[0].node_id if self.ranked else None


class NodeIncidentRef(ApiModel):
    id: str
    status: IncidentStatus
    title: str
    opened_at: UtcDatetime
    closed_at: UtcDatetime | None = None


class NodeDetail(ApiModel):
    node_id: NodeIdStr
    node_type: NodeType
    slice_id: str
    timestamp: UtcDatetime | None = None
    metrics: TelemetryMetrics | None = None  # latest frame, quality flags included
    prediction: Prediction | None = None  # None while warming up or when data is missing
    risk_class: RiskClass | None = None
    status_note: str | None = None  # why there is no prediction
    active_incident_id: str | None = None
    ranked_source_in_incident: bool = False
    incidents: list[NodeIncidentRef] = Field(default_factory=list)
    neighbours: list[GraphNeighbour] = Field(default_factory=list)


class DependencyPath(ApiModel):
    target: NodeIdStr
    nodes: list[NodeIdStr]
    kinds: list[str]
    hops: int


class Neighbourhood(ApiModel):
    node_id: NodeIdStr
    max_hops: int
    neighbours: list[GraphNeighbour]
    paths: list[DependencyPath]
