"""Per-incident explainability output (Stage 4, T52, T53)."""

from pydantic import Field

from .common import ApiModel, IncidentIdStr, NodeIdStr, UtcDatetime
from .diagnosis import MetricChange
from .enums import CalibrationStatus, DataSource, Mechanism, RiskClass
from .graph import MetricRelationship
from .prediction import ConformalInterval, FeatureContribution


class MetricChangeExplained(MetricChange):
    """Baseline versus now versus change, with the evidence that links it to other metrics."""

    abnormal: bool = False
    linked_evidence: list[str] = Field(default_factory=list)


class AuxFeature(ApiModel):
    feature: str  # for example "latency_ms:z_last"
    value: float
    shap: float  # contribution toward 'fault' in the auxiliary forest


class AuxExplanation(ApiModel):
    model: str = "random_forest"
    label: str  # always says it explains the forest, not the GRU
    score: float = Field(ge=0, le=1)
    top_features: list[AuxFeature] = Field(default_factory=list)
    agrees_with_primary: bool | None = None


class AttentionStep(ApiModel):
    timestamp: UtcDatetime
    weight: float = Field(ge=0, le=1)


class AttentionInfo(ApiModel):
    steps: list[AttentionStep]
    disclaimer: str


class Explanation(ApiModel):
    incident_id: IncidentIdStr
    node_id: NodeIdStr
    generated_at: UtcDatetime
    live: bool  # false when rebuilt from the stored incident only
    risk: float | None = Field(default=None, ge=0, le=1)
    risk_class: RiskClass | None = None
    mechanism: Mechanism | None = None
    model_id: str | None = None
    interval: ConformalInterval | None = None
    calibration_status: CalibrationStatus = CalibrationStatus.UNAVAILABLE
    calibration_note: str | None = None
    drivers: list[FeatureContribution] = Field(default_factory=list)
    abnormal_metrics: list[MetricChange] = Field(default_factory=list)
    metric_changes: list[MetricChangeExplained] = Field(default_factory=list)
    relevant_edges: list[MetricRelationship] = Field(default_factory=list)
    evidence_source: str
    source: DataSource
    aux_model: AuxExplanation | None = None
    attention: AttentionInfo | None = None
    limits: list[str] = Field(default_factory=list)


class RephraseRequest(ApiModel):
    """Stage 11 (T101): a template explanation to put in plainer words with the local model."""

    text: str = Field(min_length=1, max_length=1200)
    numbers: list[str] = Field(default_factory=list, max_length=40)


class RephraseResult(ApiModel):
    text: str  # the rephrased text, or the template text unchanged
    rephrased: bool  # true only when the local model answered and passed validation
    label: str  # "local model: ollama/<model>" or "template"
    reason: str | None = None  # why the template was kept
