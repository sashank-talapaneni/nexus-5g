"""Split conformal calibration of the risk score (T23).

Nonconformity of a calibration window is |label - score| where label is 1 (fault) or 0 (clean).
With n windows and a target coverage of 1 - alpha, q is the ceil((n + 1)(1 - alpha))-th smallest
nonconformity, and the interval for a new score p is [p - q, p + q] clipped to [0, 1]. Under
exchangeability the interval contains the true label with probability >= 1 - alpha. What this
covers is the 0/1 label of the window, measured empirically on a held-out split; it is a
calibrated interval, not a guarantee, and the simulator's windows are easier than real traffic.

Missing labels are never treated as healthy: windows without a label are dropped, and if too few
remain the last valid calibration is kept and flagged stale.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from ..schemas.common import utcnow
from ..schemas.enums import CalibrationStatus
from ..schemas.prediction import ConformalInterval

MIN_CALIBRATION_WINDOWS = 1000
DEFAULT_ALPHA = 0.10


class CalibrationError(ValueError):
    pass


@dataclass(frozen=True)
class ConformalCalibration:
    q: float
    n: int
    alpha: float
    fitted_at: datetime
    label: str = "split conformal on |label - score|"
    measured_coverage: float | None = None  # on the held-out test split, filled by evaluation
    test_windows: int | None = None
    coverage_by_class: dict[str, float] = field(default_factory=dict)
    mean_width: float | None = None

    @property
    def target(self) -> float:
        return 1.0 - self.alpha

    def to_dict(self) -> dict:
        return {
            "q": self.q,
            "n": self.n,
            "alpha": self.alpha,
            "target_coverage": self.target,
            "fitted_at": self.fitted_at.isoformat().replace("+00:00", "Z"),
            "method": self.label,
            "measured_coverage": self.measured_coverage,
            "test_windows": self.test_windows,
            "coverage_by_class": self.coverage_by_class,
            "mean_width": self.mean_width,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ConformalCalibration":
        try:
            q, n, alpha = float(d["q"]), int(d["n"]), float(d["alpha"])
            fitted = datetime.fromisoformat(str(d["fitted_at"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError) as exc:
            raise CalibrationError(f"calibration file is malformed: {exc}") from exc
        if not (0 <= q <= 1) or n < 1 or not (0 < alpha < 1):
            raise CalibrationError("calibration values are out of range")
        return cls(
            q=q,
            n=n,
            alpha=alpha,
            fitted_at=fitted,
            measured_coverage=d.get("measured_coverage"),
            test_windows=d.get("test_windows"),
            coverage_by_class=d.get("coverage_by_class") or {},
            mean_width=d.get("mean_width"),
        )


def clean_pairs(scores, labels) -> tuple[np.ndarray, np.ndarray]:
    """Keep windows that have both a score and a label. Missing labels are dropped, not zeroed."""
    s, y = [], []
    for a, b in zip(scores, labels, strict=True):
        if a is None or b is None:
            continue
        if (isinstance(b, float) and math.isnan(b)) or (isinstance(a, float) and math.isnan(a)):
            continue
        s.append(float(a))
        y.append(1.0 if b else 0.0)
    return np.asarray(s), np.asarray(y)


def fit_conformal(
    scores,
    labels,
    *,
    alpha: float = DEFAULT_ALPHA,
    min_windows: int = MIN_CALIBRATION_WINDOWS,
    now: datetime | None = None,
) -> ConformalCalibration:
    s, y = clean_pairs(scores, labels)
    n = len(s)
    if n < min_windows:
        raise CalibrationError(f"need at least {min_windows} labelled windows, got {n}")
    if y.min() == y.max():
        raise CalibrationError("calibration windows contain only one class")
    nonconf = np.sort(np.abs(y - s))
    k = math.ceil((n + 1) * (1 - alpha))
    q = 1.0 if k > n else float(nonconf[k - 1])
    return ConformalCalibration(q=min(1.0, q), n=n, alpha=alpha, fitted_at=now or utcnow())


def interval_for(score: float, cal: ConformalCalibration) -> tuple[float, float]:
    return max(0.0, score - cal.q), min(1.0, score + cal.q)


def empirical_coverage(scores, labels, cal: ConformalCalibration) -> dict:
    """Share of labelled windows whose label lies in the interval, overall and per class."""
    s, y = clean_pairs(scores, labels)
    if len(s) == 0:
        raise CalibrationError("no labelled windows to measure coverage on")
    lo, hi = np.maximum(0.0, s - cal.q), np.minimum(1.0, s + cal.q)
    inside = (y >= lo - 1e-12) & (y <= hi + 1e-12)
    by_class = {}
    for cls, name in ((1.0, "fault"), (0.0, "clean")):
        m = y == cls
        if m.any():
            by_class[name] = float(inside[m].mean())
    return {
        "coverage": float(inside.mean()),
        "windows": int(len(s)),
        "mean_width": float((hi - lo).mean()),
        "by_class": by_class,
    }


class CalibrationState:
    """The calibration used live: valid, stale (labels went missing) or unavailable."""

    def __init__(self, cal: ConformalCalibration | None = None) -> None:
        self.cal = cal
        self.stale_reason: str | None = None

    @property
    def status(self) -> CalibrationStatus:
        if self.cal is None:
            return CalibrationStatus.UNAVAILABLE
        return CalibrationStatus.STALE if self.stale_reason else CalibrationStatus.CALIBRATED

    def interval(self, score: float) -> ConformalInterval | None:
        if self.cal is None:
            return None
        lo, hi = interval_for(score, self.cal)
        return ConformalInterval(lower=lo, upper=hi, target_coverage=self.cal.target)

    def refresh(self, scores, labels, *, min_windows: int = MIN_CALIBRATION_WINDOWS) -> bool:
        """Refit from fresh labelled windows. On missing labels keep the last valid calibration."""
        if labels is None or scores is None or len(labels) == 0:
            self.stale_reason = "No labels available; keeping the last valid calibration"
            return False
        try:
            self.cal = fit_conformal(scores, labels, min_windows=min_windows)
        except CalibrationError as exc:
            self.stale_reason = f"{exc}; keeping the last valid calibration"
            return False
        self.stale_reason = None
        return True
