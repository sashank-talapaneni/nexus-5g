from pydantic import Field

from .common import ApiModel, IncidentIdStr, NodeIdStr
from .enums import ActionName, DiagnosisProvider, FaultType, RiskClass


class SimilarIncident(ApiModel):
    kb_id: str
    title: str
    match: float = Field(ge=0, le=1)


class MetricChange(ApiModel):
    """One abnormal metric at the root node: baseline vs now (units per T5)."""

    metric: str
    baseline: float | None
    current: float | None
    change_pct: float | None  # relative change, None when the baseline is zero or missing
    z: float | None  # deviation in baseline standard deviations
    quality: str = "measured"


class Diagnosis(ApiModel):
    incident_id: IncidentIdStr
    affected_node: NodeIdStr
    root_cause: str
    supporting_evidence: list[str] = Field(default_factory=list)
    recommended_action: ActionName
    risk_classification: RiskClass
    requires_human_review: bool
    provider: DiagnosisProvider
    confidence: float = Field(ge=0, le=1)
    # Required honesty label: confidence is a heuristic or model assessment, not calibrated.
    confidence_label: str = "confidence, not calibrated"
    similar_incidents: list[SimilarIncident] = Field(default_factory=list)
    validation_passed: bool = True
    validation_notes: list[str] = Field(default_factory=list)
    # Additive Stage 3 fields (T31): the label shown beside every diagnosis, the diagnosed fault
    # category, the metrics behind it and why this action was chosen.
    provider_label: str = "Offline rules"
    fault_type: FaultType | None = None
    abnormal_metrics: list[MetricChange] = Field(default_factory=list)
    action_rationale: str = ""
