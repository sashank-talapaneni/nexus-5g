from .common import ApiModel, IncidentIdStr, NodeIdStr, UtcDatetime
from .enums import AlertSeverity, DataSource, Mechanism


class Alert(ApiModel):
    id: str
    timestamp: UtcDatetime
    node_id: NodeIdStr
    slice_id: str
    severity: AlertSeverity
    score: float
    mechanism: Mechanism
    source: DataSource
    message: str
    incident_id: IncidentIdStr | None = None
    active: bool = True  # false once the hysteresis clear condition has been met
    cleared_at: UtcDatetime | None = None
    peak_score: float | None = None
