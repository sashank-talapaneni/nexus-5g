"""Observatory: active versus shadow telemetry (roadmap 10).

Active = frames of the source the app is running on. Shadow = frames stored for any other source
(an upload today, an Open5GS session later). Per-metric histograms use shared bins, and
divergence is the Jensen-Shannon divergence in bits (0 identical, 1 disjoint). Distributions only.
"""

import math
from collections.abc import Sequence

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import TelemetryRow
from .schemas.enums import DataSource
from .schemas.stage5 import MetricDistribution, Observatory, SourceComposition, SourceKind
from .sim.baseline import METRIC_NAMES

BINS = 12
SAMPLE_ROWS = 4000  # most recent frames per source
_KIND: dict[DataSource, SourceKind] = {
    DataSource.SIMULATION: "simulated",
    DataSource.OPEN5GS_LIVE: "real",
    DataSource.OPEN5GS_RECORDED: "real",
    DataSource.UPLOAD: "uploaded",
}
_LABEL = {
    DataSource.SIMULATION: "Simulation data",
    DataSource.OPEN5GS_LIVE: "Open5GS live",
    DataSource.OPEN5GS_RECORDED: "Open5GS recorded session",
    DataSource.UPLOAD: "Uploaded data",
}
UNITS = {
    "cpu": "fraction",
    "memory": "fraction",
    "packet_loss": "fraction",
    "prb_utilization": "fraction",
    "latency_ms": "ms",
    "throughput_mbps": "Mbps",
}
SHADOW_ORDER = [
    DataSource.UPLOAD,
    DataSource.OPEN5GS_RECORDED,
    DataSource.OPEN5GS_LIVE,
    DataSource.SIMULATION,
]
MIN_SAMPLES = 20
LOW, HIGH = 0.1, 0.3


def jensen_shannon(p: Sequence[float], q: Sequence[float]) -> float:
    """Jensen-Shannon divergence in bits, 0 (same) to 1 (no overlap). Inputs are normalised."""
    a = np.asarray(p, dtype=float)
    b = np.asarray(q, dtype=float)
    if a.shape != b.shape or a.size == 0:
        raise ValueError("distributions must have the same, non-zero length")
    if (a < 0).any() or (b < 0).any() or a.sum() <= 0 or b.sum() <= 0:
        raise ValueError("distributions must be non-negative with positive mass")
    a, b = a / a.sum(), b / b.sum()
    m = 0.5 * (a + b)

    def kl(x: np.ndarray, y: np.ndarray) -> float:
        mask = x > 0
        return float(np.sum(x[mask] * np.log2(x[mask] / y[mask])))

    return max(0.0, min(1.0, 0.5 * kl(a, m) + 0.5 * kl(b, m)))


def histogram(values: Sequence[float], edges: Sequence[float]) -> list[float]:
    if len(values) == 0:
        return []
    counts, _ = np.histogram(np.clip(values, edges[0], edges[-1]), bins=edges)
    return [float(c) / float(counts.sum()) for c in counts]


def _samples(session: Session, source: DataSource) -> dict[str, list[float]]:
    stmt = (
        select(TelemetryRow.metrics)
        .where(TelemetryRow.source == source.value)
        .order_by(TelemetryRow.timestamp.desc())
        .limit(SAMPLE_ROWS)
    )
    out: dict[str, list[float]] = {m: [] for m in METRIC_NAMES}
    for doc in session.scalars(stmt):
        for m in METRIC_NAMES:
            v = (doc.get(m) or {}).get("value")
            if isinstance(v, int | float) and math.isfinite(v):
                out[m].append(float(v))
    return out


def _level(d: float | None) -> str:
    if d is None:
        return "unavailable"
    return "low" if d < LOW else "moderate" if d < HIGH else "high"


def kind_note(active: SourceKind, shadow: SourceKind | None) -> str:
    if shadow is None:
        return f"Only {active} data is stored, so there is nothing to compare against."
    if active == "simulated" and shadow == "simulated":
        return "Both sides are simulated. Agreement says nothing about real networks."
    if "uploaded" in (active, shadow):
        return (
            "One side is an uploaded file, whose origin NEXUS-5G cannot verify "
            "(it may be simulated, recorded or real)."
        )
    if "real" in (active, shadow) and "simulated" in (active, shadow):
        return "One side is simulated and the other is real Open5GS data; differences are expected."
    return "Both sides are real Open5GS data."


def build_observatory(
    session: Session, active: DataSource, *, recorded_is_placeholder: bool = False
) -> Observatory:
    # a generated placeholder session is synthetic data: never present it as real Open5GS data
    KIND = dict(_KIND)  # noqa: N806
    LABEL = dict(_LABEL)  # noqa: N806
    if recorded_is_placeholder:
        KIND[DataSource.OPEN5GS_RECORDED] = "simulated"
        LABEL[DataSource.OPEN5GS_RECORDED] += " (placeholder)"
    valid = {d.value for d in DataSource}
    counts = {
        DataSource(s): int(n)
        for s, n in session.execute(
            select(TelemetryRow.source, func.count()).group_by(TelemetryRow.source)
        )
        if s in valid
    }
    order = SHADOW_ORDER
    if KIND[active] == "real":  # the lab is compared against the simulation it stands beside
        order = [DataSource.SIMULATION, *SHADOW_ORDER]
    shadow = next((s for s in order if s != active and counts.get(s, 0) > 0), None)
    total = sum(counts.values())
    composition = [
        SourceComposition(
            source=s,
            label=LABEL[s],
            kind=KIND[s],
            frames=n,
            share=(n / total) if total else 0.0,
            role="active" if s == active else "shadow" if s == shadow else "other",
        )
        for s, n in sorted(counts.items(), key=lambda kv: -kv[1])
    ]
    base = {
        "active_source": active,
        "active_label": LABEL[active],
        "active_kind": KIND[active],
        "composition": composition,
    }
    if shadow is None:
        return Observatory(
            **base,
            distributions=[],
            kind_note=kind_note(KIND[active], None),
            unavailable_reason=(
                "No shadow telemetry. Upload a telemetry file to compare it with the active source."
            ),
        )
    a_all = _samples(session, active)
    s_all = _samples(session, shadow)
    dists: list[MetricDistribution] = []
    scores: list[float] = []
    for metric in METRIC_NAMES:
        av, sv = a_all[metric], s_all[metric]
        both = av + sv
        if not both:
            continue
        lo, hi = min(both), max(both)
        if hi - lo < 1e-9:
            hi = lo + 1.0
        edges = [float(e) for e in np.linspace(lo, hi, BINS + 1)]
        ap, sp = histogram(av, edges), histogram(sv, edges)
        d = None
        if len(av) >= MIN_SAMPLES and len(sv) >= MIN_SAMPLES:
            d = round(jensen_shannon(ap, sp), 4)
            scores.append(d)
        dists.append(
            MetricDistribution(
                metric=metric,
                unit=UNITS[metric],
                bin_edges=[round(e, 6) for e in edges],
                active=[round(x, 6) for x in ap],
                shadow=[round(x, 6) for x in sp],
                active_n=len(av),
                shadow_n=len(sv),
                divergence=d,
            )
        )
    score = round(sum(scores) / len(scores), 4) if scores else None
    return Observatory(
        **base,
        shadow_source=shadow,
        shadow_label=LABEL[shadow],
        shadow_kind=KIND[shadow],
        distributions=dists,
        divergence=score,
        level=_level(score),  # type: ignore[arg-type]
        kind_note=(
            "The active source has stored no frames yet, so nothing real is shown or compared."
            if counts.get(active, 0) == 0
            else kind_note(KIND[active], KIND[shadow])
        ),
        unavailable_reason=None
        if score is not None
        else f"Fewer than {MIN_SAMPLES} values per side for every metric.",
    )
