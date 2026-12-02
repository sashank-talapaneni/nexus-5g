"""Stage 7 contract: offline benchmark results as written by scripts/run_benchmarks.py."""

from typing import Any, Literal

from pydantic import Field

from .common import ApiModel


class BenchmarkTarget(ApiModel):
    """One Part 4 pass mark with the measured value."""

    area: str
    metric: str
    value: str
    target: str
    status: Literal["pass", "fail", "not_measured"]
    evidence: str
    note: str = ""


class BenchmarkReport(ApiModel):
    available: bool
    generated_at: str | None = None
    note: str = ""
    environment: dict[str, Any] = Field(default_factory=dict)
    targets: list[BenchmarkTarget] = Field(default_factory=list)
    detection: dict[str, Any] = Field(default_factory=dict)
    localisation: dict[str, Any] = Field(default_factory=dict)
    safety: dict[str, Any] = Field(default_factory=dict)
    diagnosis: dict[str, Any] = Field(default_factory=dict)
    forecast: dict[str, Any] = Field(default_factory=dict)
    calibration: dict[str, Any] = Field(default_factory=dict)


class ResultFile(ApiModel):
    """A stored result file served as is (ablations.json, performance.json, coverage.json)."""

    available: bool
    generated_at: str | None = None
    note: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    coverage: dict[str, Any] = Field(default_factory=dict)
