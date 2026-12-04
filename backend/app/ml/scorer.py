"""GRU scorer behind the `Scorer` protocol, and the loader that decides GRU versus fallback."""

import logging
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch

from ..config_loader import ScoringConfig
from ..detect.scoring import BaselineStats, Scorer
from ..detect.windows import FEATURES, Window
from ..schemas.enums import Mechanism
from ..schemas.prediction import FeatureContribution, Prediction, WindowInfo
from .artifacts import LoadedModel, ModelUnavailable, load_artifacts
from .calibration import CalibrationState
from .features import build_input

log = logging.getLogger("nexus.model")


def predict_proba(loaded: LoadedModel, x: np.ndarray, attention: bool = False):
    """x: (B, T, C) float32 -> probabilities (B,) and optionally attention (B, T)."""
    with torch.no_grad():
        logits, attn = loaded.model(torch.from_numpy(x), return_attention=attention)
        p = torch.sigmoid(logits).numpy()
    return (p, attn.numpy()) if attention else p


class GruScorer:
    mechanism = Mechanism.TEMPORAL_GRU
    fallback_to_heuristic = True  # a window the GRU cannot score is scored by the heuristic

    def __init__(
        self, loaded: LoadedModel, calibration: CalibrationState, cfg: ScoringConfig
    ) -> None:
        self.loaded = loaded
        self.calibration = calibration
        self.min_values = cfg.window.min_values_per_metric
        self.min_metrics = cfg.window.min_scorable_metrics
        self.latency_ms: deque[float] = deque(maxlen=1000)

    def score(self, window: Window, baseline: BaselineStats | None) -> Prediction | None:
        if baseline is None:
            return None  # too little history for the baseline-relative input
        counts = window.valid_counts()
        if int((counts >= self.min_values).sum()) < self.min_metrics:
            return None
        t0 = time.perf_counter()
        x = build_input(window.values, baseline.mean, baseline.std, self.loaded.scaler)
        # row 0 = the window; rows 1-6 = the window with one metric set back to its baseline
        batch = np.repeat(x[None], 1 + len(FEATURES), axis=0)
        for j in range(len(FEATURES)):
            batch[1 + j, :, j] = 0.0  # z channel at baseline
            batch[1 + j, :, len(FEATURES) + j] = (
                np.nan_to_num(baseline.mean[j]) - self.loaded.scaler.mean[j]
            ) / self.loaded.scaler.std[j]
        p = predict_proba(self.loaded, batch)
        self.latency_ms.append((time.perf_counter() - t0) * 1000.0)
        score = float(p[0])
        drops = np.maximum(0.0, p[0] - p[1:])
        total = float(drops.sum())
        tail = window.values[-3:]
        seen = (~np.isnan(tail)).sum(axis=0)  # a metric may be missing in all of the last steps
        recent = np.where(seen > 0, np.nansum(tail, axis=0) / np.maximum(seen, 1), np.nan)
        features = [
            FeatureContribution(
                metric=name,
                contribution=round(float(drops[j]) / total, 4) if total > 0 else 0.0,
                direction="up" if recent[j] >= baseline.mean[j] else "down",
            )
            for j, name in sorted(enumerate(FEATURES), key=lambda jn: -drops[jn[0]])
            if drops[j] > 0
        ]
        return Prediction(
            node_id=window.node_id,
            slice_id=window.slice_id,
            timestamp=window.end,
            score=min(1.0, max(0.0, score)),
            mechanism=Mechanism.TEMPORAL_GRU,
            features=features,
            window=WindowInfo(
                length=window.length,
                start=window.start,
                end=window.end,
                sample_interval_s=window.interval_s,
            ),
            model_id=self.loaded.model_id,
            interval=self.calibration.interval(score),
            calibration_status=self.calibration.status,
        )


@dataclass
class ModelStatus:
    """What the runtime decided about the model, shown in the UI instead of hiding a fallback."""

    loaded: LoadedModel | None
    calibration: CalibrationState
    reason: str | None  # why the heuristic is in use, when it is

    @property
    def mechanism(self) -> Mechanism:
        return Mechanism.TEMPORAL_GRU if self.loaded else Mechanism.HEURISTIC_FALLBACK


def load_model_status(directory: Path | None = None) -> ModelStatus:
    try:
        loaded = load_artifacts(directory)
    except ModelUnavailable as exc:
        log.warning("GRU unavailable, using the heuristic fallback: %s", exc)
        return ModelStatus(None, CalibrationState(None), str(exc))
    return ModelStatus(loaded, CalibrationState(loaded.calibration), None)


def build_scorer(status: ModelStatus, cfg: ScoringConfig) -> Scorer | None:
    """The GRU scorer, or None when the engine should use the heuristic."""
    if status.loaded is None:
        return None
    return GruScorer(status.loaded, status.calibration, cfg)
