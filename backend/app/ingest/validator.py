"""Validate one raw frame (a JSON-like dict) into a TelemetryFrame, or explain why not.

Rules (T5, T6): timestamps are ISO 8601 with a timezone; node, slice and type must match the
topology; every value is a finite number in canonical units; a missing metric becomes null with
quality "unavailable", never an invented value. Anything else is rejected with a stored reason.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from ..config_loader import Topology
from ..schemas.enums import DataSource, MetricQuality
from ..schemas.telemetry import FRACTION_METRICS, NONNEGATIVE_METRICS, TelemetryFrame
from ..sim.baseline import METRIC_NAMES

CANONICAL_UNITS = {
    "cpu": "fraction",
    "memory": "fraction",
    "packet_loss": "fraction",
    "prb_utilization": "fraction",
    "latency_ms": "ms",
    "throughput_mbps": "Mbps",
}


@dataclass
class ValidationResult:
    frame: TelemetryFrame | None
    reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.frame is not None


def _reject(reason: str) -> ValidationResult:
    return ValidationResult(None, reason)


def _parse_timestamp(value: Any) -> datetime | str:
    if not isinstance(value, str) or not value:
        return "timestamp is missing or not a string; use ISO 8601 UTC like 2026-01-01T00:00:00Z"
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        return f"timestamp {value!r} is not ISO 8601"
    if ts.tzinfo is None or ts.utcoffset() is None:
        return f"timestamp {value!r} has no timezone; send UTC with a trailing Z (T30)"
    return ts.astimezone(UTC)


def _metric(name: str, raw: Any) -> dict[str, Any] | str:
    """Return {value, quality} or an error string."""
    if raw is None:
        return {"value": None, "quality": MetricQuality.UNAVAILABLE.value}
    quality = MetricQuality.MEASURED.value
    value = raw
    if isinstance(raw, dict):
        unknown = set(raw) - {"value", "quality"}
        if unknown:
            return f"metric {name} has unknown keys {sorted(unknown)}"
        value = raw.get("value")
        q = raw.get("quality", MetricQuality.MEASURED.value)
        try:
            quality = MetricQuality(q).value
        except ValueError:
            return f"metric {name} has unknown quality {q!r}"
        if value is None:
            return {"value": None, "quality": MetricQuality.UNAVAILABLE.value}
        if quality == MetricQuality.UNAVAILABLE.value:
            return f"metric {name} is marked unavailable but has a value"
    if isinstance(value, bool) or not isinstance(value, int | float):
        return f"metric {name}={value!r} is not a number"
    value = float(value)
    if not math.isfinite(value):
        return f"metric {name} is not finite ({value})"
    if name in FRACTION_METRICS and not 0.0 <= value <= 1.0:
        return (
            f"{name}={value} is outside 0-1; send a fraction, not a percentage (T5). "
            "Wrong unit or scale?"
        )
    if name in NONNEGATIVE_METRICS and value < 0:
        return f"{name}={value} is negative"
    return {"value": value, "quality": quality}


def validate_raw(
    raw: Any,
    topology: Topology,
    *,
    now: datetime | None = None,
    max_future_s: float | None = None,
) -> ValidationResult:
    if not isinstance(raw, dict):
        return _reject("frame is not an object")

    ts = _parse_timestamp(raw.get("timestamp"))
    if isinstance(ts, str):
        return _reject(ts)
    if max_future_s is not None and now is not None and ts > now + timedelta(seconds=max_future_s):
        return _reject(f"timestamp {ts.isoformat()} is in the future")

    node_id = raw.get("node_id")
    node = next((n for n in topology.nodes if n.id == node_id), None)
    if node is None:
        return _reject(f"unknown node_id {node_id!r}; not in the topology")
    for key, expected in (("slice_id", node.slice_id), ("node_type", node.type.value)):
        got = raw.get(key)
        if got is not None and got != expected:
            return _reject(f"{key} {got!r} does not match topology ({node_id} is {expected!r})")

    try:
        source = DataSource(raw.get("source"))
    except ValueError:
        return _reject(f"unknown source {raw.get('source')!r}")

    units = raw.get("units")
    if units is not None:
        if not isinstance(units, dict):
            return _reject("units must be an object of metric to unit")
        for name, unit in units.items():
            if name in CANONICAL_UNITS and unit != CANONICAL_UNITS[name]:
                return _reject(
                    f"{name} sent in {unit!r}; canonical unit is {CANONICAL_UNITS[name]!r} (T5)"
                )

    raw_metrics = raw.get("metrics")
    if not isinstance(raw_metrics, dict):
        return _reject("metrics is missing or not an object")
    unknown = set(raw_metrics) - set(METRIC_NAMES)
    if unknown:
        return _reject(f"unknown metric names {sorted(unknown)}")

    metrics: dict[str, Any] = {}
    for name in METRIC_NAMES:
        m = _metric(name, raw_metrics.get(name))
        if isinstance(m, str):
            return _reject(m)
        metrics[name] = m
    if all(m["value"] is None for m in metrics.values()):
        return _reject("no usable metrics in frame")

    try:
        frame = TelemetryFrame.model_validate(
            {
                "timestamp": ts,
                "slice_id": node.slice_id,
                "node_id": node.id,
                "node_type": node.type.value,
                "source": source.value,
                "metrics": metrics,
                "fault_label": raw.get("fault_label"),
                "fault_type": raw.get("fault_type"),
                "scenario_id": raw.get("scenario_id"),
            }
        )
    except ValidationError as e:
        first = e.errors()[0]
        return _reject(f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}")
    return ValidationResult(frame)
