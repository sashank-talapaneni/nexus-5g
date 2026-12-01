from pydantic import Field

from .common import ApiModel, NodeIdStr, UtcDatetime


class ForecastPoint(ApiModel):
    horizon_s: int = Field(ge=1)
    metric: str
    projected_value: float | None
    projected_risk: float | None = Field(default=None, ge=0, le=1)


class SlaBreach(ApiModel):
    metric: str
    limit: float
    time_to_breach_s: float | None = None


class Forecast(ApiModel):
    node_id: NodeIdStr
    generated_at: UtcDatetime
    available: bool
    method: str = "trend extrapolation"
    label: str = "Estimate"
    points: list[ForecastPoint] = Field(default_factory=list)
    breaches: list[SlaBreach] = Field(default_factory=list)
    unavailable_reason: str | None = None
