"""Stage 5 contracts: provenance, observatory, uploads, hosted LLM setting, live monitoring."""

from typing import Literal

from pydantic import Field

from .common import ApiModel, IncidentIdStr, NodeIdStr, UtcDatetime
from .enums import CalibrationStatus, DataSource, Mechanism, MetricQuality


# ---- provenance (roadmap 10) ---------------------------------------------------------------
class ProvenanceStep(ApiModel):
    key: Literal[
        "telemetry", "normalised", "model_input", "mechanism", "calibration", "evidence", "safety"
    ]
    title: str
    summary: str
    details: list[str] = Field(default_factory=list)
    available: bool = True  # false when this step has no data yet, with the reason in summary


class CheckpointIdentity(ApiModel):
    loaded: bool
    model_id: str | None = None
    sha256: str | None = None
    architecture: str | None = None
    trained_on: str | None = None
    feature_order: list[str] = Field(default_factory=list)
    note: str | None = None  # why no checkpoint is in use


class Provenance(ApiModel):
    incident_id: IncidentIdStr
    node_id: NodeIdStr
    generated_at: UtcDatetime
    source: DataSource
    source_label: str
    steps: list[ProvenanceStep]
    checkpoint: CheckpointIdentity
    mechanism: Mechanism | None = None
    calibration_status: CalibrationStatus = CalibrationStatus.UNAVAILABLE
    attention_disclaimer: str
    complete: bool  # every step has data


# ---- observatory ---------------------------------------------------------------------------
SourceKind = Literal["simulated", "real", "uploaded"]


class SourceComposition(ApiModel):
    source: DataSource
    label: str
    kind: SourceKind
    frames: int
    share: float = Field(ge=0, le=1)
    role: Literal["active", "shadow", "other"]


class MetricDistribution(ApiModel):
    metric: str
    unit: str
    bin_edges: list[float]
    active: list[float]  # probabilities per bin, sums to 1 (empty when no data)
    shadow: list[float]
    active_n: int
    shadow_n: int
    divergence: float | None = Field(default=None, ge=0, le=1)  # Jensen-Shannon, base 2


class Observatory(ApiModel):
    active_source: DataSource
    active_label: str
    active_kind: SourceKind
    shadow_source: DataSource | None = None
    shadow_label: str | None = None
    shadow_kind: SourceKind | None = None
    composition: list[SourceComposition]
    distributions: list[MetricDistribution]
    divergence: float | None = Field(default=None, ge=0, le=1)  # mean over metrics with data
    level: Literal["low", "moderate", "high", "unavailable"] = "unavailable"
    kind_note: str  # simulation versus real data, in words
    unavailable_reason: str | None = None
    disclaimer: str = (
        "Divergence shows how two telemetry distributions differ. It is not proof that "
        "predictions are valid or invalid."
    )


# ---- uploads (T28) -------------------------------------------------------------------------
class UploadErrorItem(ApiModel):
    where: str  # "row 12", "frame 3", "file"
    message: str


class UploadRecord(ApiModel):
    id: str
    kind: Literal["telemetry", "topology"]
    filename: str
    sha256: str
    size_bytes: int
    uploaded_at: UtcDatetime
    rows: int
    nodes: int
    first_timestamp: UtcDatetime | None = None
    last_timestamp: UtcDatetime | None = None
    source: DataSource | None = None  # "upload" for telemetry
    label: str = "Uploaded data"
    quality_counts: dict[str, int] = Field(default_factory=dict)


class UploadResult(ApiModel):
    accepted: bool
    record: UploadRecord | None = None
    errors: list[UploadErrorItem] = Field(default_factory=list)  # first few only
    error_count: int = 0
    stored_nothing: bool = True
    message: str


class UploadsResponse(ApiModel):
    uploads: list[UploadRecord]
    max_bytes: int
    telemetry_columns: list[str]
    topology_in_use: (
        bool  # an uploaded topology validates telemetry uploads (never the live stream)
    )


# ---- hosted LLM setting (T19) ---------------------------------------------------------------
class LlmProviderOption(ApiModel):
    name: Literal["offline", "anthropic", "openai", "ollama"]
    label: str
    enabled: bool
    reason: str | None = None  # why it is disabled
    model: str | None = None


class LlmSetting(ApiModel):
    selected: Literal["offline", "anthropic", "openai", "ollama"]
    active_label: str  # "LLM: <provider>/<model>" or "Offline rules"
    options: list[LlmProviderOption]
    note: str
    available: bool = True  # the selected provider can answer right now
    automatic: bool = False  # chosen automatically (Ollama when it is reachable)
    budget_s: float | None = None  # longest a diagnosis waits for a model


class LlmSelect(ApiModel):
    provider: Literal["offline", "anthropic", "openai", "ollama"]


# ---- monitoring and metric availability ---------------------------------------------------
class LiveMonitoring(ApiModel):
    generated_at: UtcDatetime
    source_label: str
    uptime_s: float
    frames_accepted: int
    frames_rejected: int
    ingestion_rate_fps: float | None = None  # frames per wall-clock second since start
    ingestion_rate_ticks_per_min: float | None = None
    fault_to_alert_latency_s: float | None = None  # median over this run's injected faults
    fault_to_alert_samples: int = 0
    websocket_clients: int
    process_cpu_percent: float | None = None
    process_memory_mb: float | None = None
    last_frame_at: UtcDatetime | None = None
    note: str = "Measured on this running app only. Offline benchmarks are on the other tab."


class MetricAvailabilityRow(ApiModel):
    metric: str
    label: str
    unit: str
    source_or_derivation: str
    quality: MetricQuality  # dominant quality across nodes in the latest tick
    counts: dict[str, int] = Field(default_factory=dict)


class NodeMetricQuality(ApiModel):
    node_id: NodeIdStr
    metric: str
    quality: MetricQuality
    method: str  # how the value was obtained, in words


class MetricAvailability(ApiModel):
    nodes: list[NodeMetricQuality] = Field(default_factory=list)  # latest tick, every node and KPI
    source_label: str
    timestamp: UtcDatetime | None = None
    rows: list[MetricAvailabilityRow]
    ingestion_accepted: int
    ingestion_rejected: int
    reject_reasons: dict[str, int] = Field(default_factory=dict)
