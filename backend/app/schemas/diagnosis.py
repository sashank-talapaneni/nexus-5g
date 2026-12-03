from pydantic import Field

from .common import ApiModel, IncidentIdStr, NodeIdStr
from .enums import ActionName, DiagnosisProvider, FaultType, RiskClass
from .rag import EvidenceItem, RetrievedContext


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
    # Additive Stage 10 fields (T84, T85): what the reasoner was given and how it answered
    evidence_items: list[EvidenceItem] = Field(default_factory=list)
    retrieved_context: RetrievedContext | None = None
    reasoner_model: str | None = None  # model that produced this answer; None for offline rules
    reasoning: str = ""  # the model's own short explanation, shown as such
    schema_valid: bool | None = None  # a model's reply matched the schema; None = no model called
    fallback_reason: str | None = None  # why the offline rules answered instead of the model
    latency_s: float | None = Field(default=None, ge=0)
    cached: bool = False
