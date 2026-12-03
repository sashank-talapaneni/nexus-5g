from pydantic import Field

from .common import ApiModel, NodeIdStr, UtcDatetime
from .enums import ActionName


class ForecastPoint(ApiModel):
    horizon_s: int = Field(ge=1)
    metric: str
    projected_value: float | None
    projected_risk: float | None = Field(default=None, ge=0, le=1)


class SlaBreach(ApiModel):
    metric: str
    limit: float
    time_to_breach_s: float | None = None  # 0 when already beyond the limit; None = no breach seen
    # Additive Stage 4 fields
    current_value: float | None = None
    breached_now: bool = False
    slope_per_min: float | None = None


class Forecast(ApiModel):
    node_id: NodeIdStr
    generated_at: UtcDatetime
    available: bool
    method: str = "trend extrapolation"
    label: str = "Estimate"
    points: list[ForecastPoint] = Field(default_factory=list)
    breaches: list[SlaBreach] = Field(default_factory=list)
    unavailable_reason: str | None = None
    # Additive Stage 4 fields
    history_points: int = 0
    history_span_s: float | None = None
    sample_interval_s: float | None = None
    sla_slice: str | None = None
    preventive_action: ActionName | None = None  # a catalogue action, a suggestion only
    preventive_note: str | None = None
    current: dict[str, float] = Field(default_factory=dict)  # fitted value now, per metric
