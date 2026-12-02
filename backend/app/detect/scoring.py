"""Scorers (T7, T39, T40). Every Prediction carries its mechanism.

`ThresholdScorer` is the evaluation baseline and is never shown in the UI. `HeuristicScorer` is the
shipped fallback (`heuristic_fallback`): weighted, normalised deviation from a rolling quiet
baseline plus trend. Stage 4 adds GRU scorers behind the same `Scorer` protocol.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from ..config_loader import BaselineConfig, HeuristicConfig, ScoringConfig, SlaConfig
from ..schemas.enums import CalibrationStatus, Mechanism
from ..schemas.prediction import FeatureContribution, Prediction, WindowInfo
from .windows import FEATURES, Window

HEURISTIC_MODEL_ID = "heuristic_v1"
THRESHOLD_MODEL_ID = "threshold_baseline_v1"


@dataclass(frozen=True)
class BaselineStats:
    mean: np.ndarray  # (6,) NaN where unknown
    std: np.ndarray  # (6,) already floored
    n: int


class NodeBaseline:
    """Rolling quiet baseline of one node. The engine decides which samples count as quiet."""

    def __init__(self, cfg: BaselineConfig) -> None:
        self.cfg = cfg
        self.samples: deque[np.ndarray] = deque(maxlen=cfg.history_ticks)

    def add(self, vector: np.ndarray) -> None:
        self.samples.append(vector)

    @property
    def n(self) -> int:
        return len(self.samples)

    def ready(self) -> bool:
        return self.n >= self.cfg.min_ticks

    def stats(self) -> BaselineStats | None:
        if not self.ready():
            return None
        arr = np.vstack(self.samples)
        ok = ~np.isnan(arr)
        count = ok.sum(axis=0)
        total = np.where(ok, arr, 0.0).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
            dev = np.where(ok, arr - mean, 0.0)
            std = np.where(count > 1, np.sqrt((dev**2).sum(axis=0) / np.maximum(count - 1, 1)), 0.0)
        floors = np.array([self.cfg.abs_floor.get(m, 0.0) for m in FEATURES])
        std = np.maximum(std, np.maximum(self.cfg.rel_floor * np.abs(np.nan_to_num(mean)), floors))
        return BaselineStats(mean=mean, std=std, n=self.n)


class Scorer(Protocol):
    mechanism: Mechanism

    def score(self, window: Window, baseline: BaselineStats | None) -> Prediction | None:
        """A Prediction, or None when the window cannot be scored (missing data, warm-up)."""
        ...


@dataclass
class Analysis:
    """Everything the heuristic computed for one window; localisation reuses the z-scores."""

    score: float
    z: dict[str, float] = field(default_factory=dict)  # signed deviation in the bad direction
    parts: dict[str, float] = field(default_factory=dict)  # per-metric weight x anomaly
    moved_up: dict[str, bool] = field(default_factory=dict)
    scorable: list[str] = field(default_factory=list)


def _prediction(
    window: Window,
    score: float,
    mechanism: Mechanism,
    model_id: str,
    features: list[FeatureContribution],
) -> Prediction:
    return Prediction(
        node_id=window.node_id,
        slice_id=window.slice_id,
        timestamp=window.end,
        score=float(min(1.0, max(0.0, score))),
        mechanism=mechanism,
        features=features,
        window=WindowInfo(
            length=window.length,
            start=window.start,
            end=window.end,
            sample_interval_s=window.interval_s,
        ),
        model_id=model_id,
        calibration_status=CalibrationStatus.UNAVAILABLE,
    )


class HeuristicScorer:
    mechanism = Mechanism.HEURISTIC_FALLBACK

    def __init__(self, cfg: ScoringConfig) -> None:
        self.cfg: HeuristicConfig = cfg.heuristic
        self.min_values = cfg.window.min_values_per_metric
        self.min_metrics = cfg.window.min_scorable_metrics

    def analyse(self, window: Window, baseline: BaselineStats | None) -> Analysis | None:
        if baseline is None:
            return None
        h = self.cfg
        counts = window.valid_counts()
        out = Analysis(score=0.0)
        keep = 1.0
        span = h.saturation - h.dead_zone
        for j, name in enumerate(FEATURES):
            mean = baseline.mean[j]
            if counts[j] < self.min_values or np.isnan(mean):
                continue
            col = window.values[:, j]
            ok = ~np.isnan(col)
            direction = h.bad_direction[name]
            std = baseline.std[j]
            recent = col[ok][-h.recent_steps :]
            z = direction * (float(recent.mean()) - mean) / std
            d = min(1.0, max(0.0, (z - h.dead_zone) / span))
            idx = np.flatnonzero(ok)
            slope = float(np.polyfit(idx, col[ok], 1)[0]) if len(idx) >= 3 else 0.0
            z_trend = direction * slope * (window.length - 1) / std
            t = min(1.0, max(0.0, (z_trend - h.dead_zone) / span))
            m = (1 - h.trend_weight) * d + (h.trend_weight * t if d > 0 else 0.0)
            part = h.weights[name] * m
            keep *= 1.0 - part
            out.z[name] = z
            out.parts[name] = part
            out.moved_up[name] = float(recent.mean()) >= mean
            out.scorable.append(name)
        if len(out.scorable) < self.min_metrics:
            return None
        out.score = 1.0 - keep
        return out

    def predict(
        self, window: Window, baseline: BaselineStats | None
    ) -> tuple[Prediction | None, Analysis | None]:
        """Prediction plus the analysis behind it (localisation reuses the z-scores)."""
        a = self.analyse(window, baseline)
        if a is None:
            return None, None
        total = sum(a.parts.values())
        features = [
            FeatureContribution(
                metric=name,
                contribution=round(part / total, 4) if total > 0 else 0.0,
                direction="up" if a.moved_up[name] else "down",
            )
            for name, part in sorted(a.parts.items(), key=lambda kv: -kv[1])
            if part > 0
        ]
        return _prediction(window, a.score, self.mechanism, HEURISTIC_MODEL_ID, features), a

    def score(self, window: Window, baseline: BaselineStats | None) -> Prediction | None:
        return self.predict(window, baseline)[0]


class ThresholdScorer:
    """Static limits on the latest frame. Evaluation baseline only (T40)."""

    mechanism = Mechanism.HEURISTIC_FALLBACK

    def __init__(self, cfg: ScoringConfig, sla: SlaConfig) -> None:
        self.cfg = cfg.threshold_baseline
        self.sla = sla

    def score(self, window: Window, baseline: BaselineStats | None = None) -> Prediction | None:
        last = window.values[-1]
        c = self.cfg
        breaches: dict[str, float] = {}

        def check(name: str, limit: float, above: bool = True) -> None:
            v = last[FEATURES.index(name)]
            if np.isnan(v):
                return
            if (v > limit) if above else (v < limit):
                breaches[name] = 1.0

        check("cpu", c.cpu)
        check("memory", c.memory)
        check("prb_utilization", c.prb_utilization)
        check("packet_loss", c.packet_loss)
        if c.latency_slice_sla and window.slice_id in self.sla.slices:
            check("latency_ms", self.sla.slices[window.slice_id].max_latency_ms)
        if c.throughput_floor_mbps > 0:
            check("throughput_mbps", c.throughput_floor_mbps, above=False)
        if np.isnan(last).all():
            return None
        score = 1.0 if breaches else 0.0
        feats = [
            FeatureContribution(metric=k, contribution=round(1 / len(breaches), 4), direction="up")
            for k in breaches
        ]
        return _prediction(window, score, self.mechanism, THRESHOLD_MODEL_ID, feats)
