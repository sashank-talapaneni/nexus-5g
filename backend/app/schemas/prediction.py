from pydantic import Field

from .common import ApiModel, NodeIdStr, UtcDatetime
from .enums import CalibrationStatus, Mechanism


class FeatureContribution(ApiModel):
    metric: str
    contribution: float
    direction: str | None = None  # "up" or "down"


class WindowInfo(ApiModel):
    length: int = Field(ge=1)
    start: UtcDatetime
    end: UtcDatetime
    sample_interval_s: float | None = Field(default=None, gt=0)


class ConformalInterval(ApiModel):
    lower: float = Field(ge=0, le=1)
    upper: float = Field(ge=0, le=1)
    target_coverage: float = Field(gt=0, lt=1)


class Prediction(ApiModel):
    node_id: NodeIdStr
    slice_id: str
    timestamp: UtcDatetime
    score: float = Field(ge=0, le=1)  # fault-classification risk score
    mechanism: Mechanism
    features: list[FeatureContribution] = Field(default_factory=list)
    window: WindowInfo | None = None
    model_id: str | None = None
    interval: ConformalInterval | None = None
    calibration_status: CalibrationStatus = CalibrationStatus.UNAVAILABLE
