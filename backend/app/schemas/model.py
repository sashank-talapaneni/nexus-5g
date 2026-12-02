"""Model identity, calibration status and the metric relationship graph (Stage 4, T31)."""

from pydantic import Field

from .common import ApiModel, UtcDatetime
from .enums import CalibrationStatus, Mechanism
from .graph import MetricRelationship


class CalibrationInfo(ApiModel):
    status: CalibrationStatus
    method: str = "split conformal on |label - score|"
    target_coverage: float | None = None
    calibration_windows: int = 0
    meets_min_windows: bool = False  # at least 1,000 windows
    q: float | None = None
    measured_coverage: float | None = None  # on a held-out test split, simulator data
    test_windows: int | None = None
    coverage_by_class: dict[str, float] = Field(default_factory=dict)
    mean_interval_width: float | None = None
    fitted_at: UtcDatetime | None = None
    note: str | None = None  # why it is unavailable or stale


class ModelInfo(ApiModel):
    loaded: bool
    mechanism: Mechanism  # what scores nodes right now
    model_id: str | None = None
    checkpoint_sha256: str | None = None
    architecture: str | None = None
    window_length: int | None = None
    feature_order: list[str] = Field(default_factory=list)
    trained_on: str | None = None
    fallback_reason: str | None = None  # set whenever the heuristic is in use
    calibration: CalibrationInfo
    inference_latency_ms_median: float | None = None
    evaluation: dict[str, float | str | None] = Field(default_factory=dict)  # from results/
    disclaimer: str = (
        "Trained and evaluated on simulator data only. A GRU with temporal attention over one "
        "node window; no graph message passing."
    )


class MetricGraphResponse(ApiModel):
    edges: list[MetricRelationship]
    method: str
    built_from: str | None = None
    priors: list[str] = Field(default_factory=list)  # candidate edges, direction assumed
    note: str
