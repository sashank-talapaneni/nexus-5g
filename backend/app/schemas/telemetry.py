"""Telemetry frame. Canonical units per T5, quality flags per T6."""

from typing import Self

from pydantic import Field, model_validator

from .common import ApiModel, NodeIdStr, UtcDatetime
from .enums import DataSource, FaultType, MetricQuality, NodeType


class Metric(ApiModel):
    """One measurement. A null value must carry quality 'unavailable', never an invented number."""

    value: float | None = None
    quality: MetricQuality

    @model_validator(mode="after")
    def _null_means_unavailable(self) -> Self:
        if self.value is None and self.quality != MetricQuality.UNAVAILABLE:
            raise ValueError("a null metric value must have quality 'unavailable'")
        if self.value is not None and self.quality == MetricQuality.UNAVAILABLE:
            raise ValueError("quality 'unavailable' requires a null value")
        return self


FRACTION_METRICS = ("cpu", "memory", "packet_loss", "prb_utilization")
NONNEGATIVE_METRICS = ("latency_ms", "throughput_mbps")


class TelemetryMetrics(ApiModel):
    """Canonical units: fractions 0-1 for cpu, memory, packet_loss, prb_utilization."""

    cpu: Metric
    memory: Metric
    packet_loss: Metric
    prb_utilization: Metric
    latency_ms: Metric
    throughput_mbps: Metric

    @model_validator(mode="after")
    def _ranges(self) -> Self:
        for name in FRACTION_METRICS:
            v = getattr(self, name).value
            if v is not None and not 0.0 <= v <= 1.0:
                raise ValueError(f"{name} must be a fraction between 0 and 1 (got {v}); see T5")
        for name in NONNEGATIVE_METRICS:
            v = getattr(self, name).value
            if v is not None and v < 0:
                raise ValueError(f"{name} must be >= 0 (got {v})")
        return self


class TelemetryFrame(ApiModel):
    timestamp: UtcDatetime
    slice_id: str = Field(min_length=1)
    node_id: NodeIdStr
    node_type: NodeType
    source: DataSource
    metrics: TelemetryMetrics
    # Ground truth is optional and only present for simulation or labelled uploads.
    fault_label: bool | None = None
    fault_type: FaultType | None = None
    scenario_id: str | None = None

    @model_validator(mode="after")
    def _consistency(self) -> Self:
        if not self.node_id.startswith(self.node_type.value + "_"):
            raise ValueError("node_type does not match node_id prefix")
        if self.fault_type is not None and self.fault_label is False:
            raise ValueError("fault_type given but fault_label is false")
        return self
