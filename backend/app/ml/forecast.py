"""Forecasting with real timestamps, SLA checks and time to breach (T54).

Method: damped linear trend fitted to the last FIT_POINTS samples against their real timestamps
(seconds), used only when the slope is statistically distinguishable from noise (|t| >= T_MIN);
otherwise the forecast is the smoothed level, which equals persistence for flat data. Risk at a
horizon is the heuristic scorer's noisy-OR applied to the projected values. The output is an
estimate, never a prediction of a future fault, and it is unavailable when sample spacing is
irregular. It is evaluated against a last-value persistence baseline in scripts/eval_forecast.py,
separately from detection (detection AUC is not forecast evidence).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from ..config_loader import ScoringConfig, SlaConfig
from ..detect.scoring import BaselineStats
from ..detect.windows import FEATURES
from ..schemas.enums import ActionName
from ..schemas.forecast import Forecast, ForecastPoint, SlaBreach

HORIZONS_S = (60, 180, 300)
FIT_POINTS = 24
MIN_POINTS = 12
T_MIN = 3.0
DAMPING_TAU_S = 1200.0
MAX_TTB_S = 1800.0
IRREGULAR_FACTOR = 1.5
METHOD = "damped linear trend on real timestamps, heuristic risk of projected values"
FRACTIONS = {"cpu", "memory", "packet_loss", "prb_utilization"}

SLA_METRICS = {  # metric -> SlaConfig field, preventive action from the approved catalogue
    "latency_ms": ("max_latency_ms", ActionName.LOW_LATENCY_ROUTE),
    "packet_loss": ("max_packet_loss", ActionName.ALTERNATE_PATH),
    "prb_utilization": ("max_utilization", ActionName.SCALE_CAPACITY),
}


@dataclass(frozen=True)
class TrendFit:
    level: (
        float  # fitted value at the last timestamp (the last value when there is no steady trend)
    )
    slope: float  # units per second
    t_stat: float
    n: int
    steady: bool = True  # both halves of the window slope the same way, so it is a trend


def check_regular(timestamps: Sequence[datetime]) -> tuple[float | None, str | None]:
    """(median interval in seconds, None) when spacing is regular, else (None, reason)."""
    if len(timestamps) < MIN_POINTS:
        return None, f"Only {len(timestamps)} samples; need at least {MIN_POINTS}"
    dts = np.array(
        [(b - a).total_seconds() for a, b in zip(timestamps, timestamps[1:], strict=False)]
    )
    if (dts <= 0).any():
        return None, "Timestamps are not strictly increasing"
    med = float(np.median(dts))
    if (dts > IRREGULAR_FACTOR * med).any() or (dts < med / IRREGULAR_FACTOR).any():
        return None, "Sample intervals are irregular, so no forecast is made"
    return med, None


def fit_trend(t_s: np.ndarray, v: np.ndarray) -> TrendFit | None:
    """Least squares of v on t_s (seconds). The level is evaluated at the last timestamp."""
    ok = ~np.isnan(v)
    t, y = t_s[ok], v[ok]
    if len(t) < MIN_POINTS:
        return None
    tc = t - t[-1]
    sxx = float((tc - tc.mean()) @ (tc - tc.mean()))
    if sxx <= 0:
        return None
    slope = float((tc - tc.mean()) @ (y - y.mean()) / sxx)
    intercept = float(y.mean() - slope * tc.mean())
    resid = y - (intercept + slope * tc)
    dof = max(1, len(t) - 2)
    se = math.sqrt(float(resid @ resid) / dof / sxx)
    t_stat = slope / se if se > 1e-12 else (math.inf if slope != 0 else 0.0)
    # A step inside the window (abrupt fault) gives a big whole-window slope but flat recent
    # data. Require each half of the window to carry at least half of the trend (so it has lasted
    # at least half the window) before extrapolating.
    half = len(t) // 2
    recent, early = _slope(tc[half:], y[half:]), _slope(tc[:half], y[:half])
    steady = abs(t_stat) >= T_MIN and all(
        s * slope > 0 and abs(s) >= 0.5 * abs(slope) for s in (recent, early)
    )
    level = intercept if steady else float(y[-1])
    return TrendFit(level=level, slope=slope, t_stat=t_stat, n=len(t), steady=steady)


def _slope(t: np.ndarray, y: np.ndarray) -> float:
    tc = t - t.mean()
    sxx = float(tc @ tc)
    return float(tc @ (y - y.mean()) / sxx) if sxx > 0 else 0.0


def effective_horizon(h_s: float, tau: float = DAMPING_TAU_S) -> float:
    return tau * (1.0 - math.exp(-h_s / tau))


def project(fit: TrendFit, h_s: float, metric: str, *, tau: float = DAMPING_TAU_S) -> float:
    value = fit.level
    if fit.steady:
        value += fit.slope * effective_horizon(h_s, tau)
    lo, hi = (0.0, 1.0) if metric in FRACTIONS else (0.0, math.inf)
    return float(min(hi, max(lo, value)))


def time_to_breach(fit: TrendFit, limit: float, *, tau: float = DAMPING_TAU_S) -> float | None:
    """Seconds until the damped trend reaches `limit` from below; None if it never does."""
    if fit.level >= limit:
        return 0.0
    if not fit.steady or fit.slope <= 0:
        return None
    ratio = (limit - fit.level) / (fit.slope * tau)
    if ratio >= 1.0:
        return None
    t = -tau * math.log(1.0 - ratio)
    return t if t <= MAX_TTB_S else None


def projected_risk(
    values: dict[str, float], baseline: BaselineStats | None, cfg: ScoringConfig
) -> float | None:
    """Noisy-OR of the heuristic's per-metric anomaly applied to projected values."""
    if baseline is None:
        return None
    h = cfg.heuristic
    span = h.saturation - h.dead_zone
    keep = 1.0
    used = 0
    for j, name in enumerate(FEATURES):
        v, mean = values.get(name), baseline.mean[j]
        if v is None or np.isnan(mean):
            continue
        z = h.bad_direction[name] * (v - mean) / baseline.std[j]
        d = min(1.0, max(0.0, (z - h.dead_zone) / span))
        keep *= 1.0 - h.weights[name] * d
        used += 1
    return None if used == 0 else float(1.0 - keep)


def make_forecast(
    node_id: str,
    slice_id: str,
    timestamps: Sequence[datetime],
    series: dict[str, Sequence[float | None]],
    *,
    sla: SlaConfig,
    cfg: ScoringConfig,
    baseline: BaselineStats | None,
    generated_at: datetime,
    horizons_s: Sequence[int] = HORIZONS_S,
) -> Forecast:
    ts = list(timestamps)[-FIT_POINTS:]
    interval, reason = check_regular(ts)
    if interval is None:
        return Forecast(
            node_id=node_id,
            generated_at=generated_at,
            available=False,
            method=METHOD,
            unavailable_reason=reason,
            history_points=len(ts),
        )
    t_s = np.array([(t - ts[-1]).total_seconds() for t in ts])
    fits: dict[str, TrendFit] = {}
    for metric in FEATURES:
        raw = list(series.get(metric, []))[-FIT_POINTS:]
        if len(raw) != len(ts):
            continue
        fit = fit_trend(t_s, np.array([np.nan if x is None else x for x in raw], dtype=float))
        if fit is not None:
            fits[metric] = fit
    if not fits:
        return Forecast(
            node_id=node_id,
            generated_at=generated_at,
            available=False,
            method=METHOD,
            unavailable_reason="Metrics are missing in the recent window",
            history_points=len(ts),
            sample_interval_s=interval,
        )
    points: list[ForecastPoint] = []
    for h in horizons_s:
        proj = {m: project(f, h, m) for m, f in fits.items()}
        risk = projected_risk(proj, baseline, cfg)
        for m, v in proj.items():
            points.append(
                ForecastPoint(
                    horizon_s=h,
                    metric=m,
                    projected_value=round(v, 6),
                    projected_risk=None if risk is None else round(risk, 4),
                )
            )
    breaches: list[SlaBreach] = []
    limits = sla.slices.get(slice_id)
    action: ActionName | None = None
    action_note: str | None = None
    if limits is not None:
        soonest: tuple[float, str] | None = None
        for metric, (field, _act) in SLA_METRICS.items():
            fit = fits.get(metric)
            if fit is None:
                continue
            limit = float(getattr(limits, field))
            ttb = time_to_breach(fit, limit)
            breaches.append(
                SlaBreach(
                    metric=metric,
                    limit=limit,
                    time_to_breach_s=None if ttb is None else round(ttb, 1),
                    current_value=round(fit.level, 6),
                    breached_now=fit.level >= limit,
                    slope_per_min=round(fit.slope * 60.0, 6),
                )
            )
            if ttb is not None and (soonest is None or ttb < soonest[0]):
                soonest = (ttb, metric)
        if soonest is not None:
            action = SLA_METRICS[soonest[1]][1]
            when = (
                "already beyond" if soonest[0] == 0 else f"projected to reach in {soonest[0]:.0f} s"
            )
            action_note = (
                f"{soonest[1]} is {when} its {slice_id} SLA limit. Suggested catalogue action: "
                f"{action.value}. It is a suggestion only: it must pass the safety gate and is "
                "simulated, never executed."
            )
    return Forecast(
        node_id=node_id,
        generated_at=generated_at,
        available=True,
        method=METHOD,
        points=points,
        current={m: round(f.level, 6) for m, f in fits.items()},
        breaches=breaches,
        history_points=len(ts),
        history_span_s=round(abs(t_s[0]), 1),
        sample_interval_s=interval,
        preventive_action=action,
        preventive_note=action_note,
        sla_slice=slice_id if limits is not None else None,
    )
