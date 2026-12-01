from pydantic import Field

from .common import ApiModel, IncidentIdStr, NodeIdStr
from .enums import ActionName, DiagnosisProvider, RiskClass


class SimilarIncident(ApiModel):
    kb_id: str
    title: str
    match: float = Field(ge=0, le=1)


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
