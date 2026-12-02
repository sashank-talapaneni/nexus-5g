"""Windowing service (T39).

A window is the last `length` frames of one node in chronological order, as an array of shape
(length, 6) in the fixed feature order below. Missing values are NaN and are never filled here:
scorers ignore them. `ffill_for_model` is an explicit, model-only helper for Stage 4.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from ..schemas.telemetry import TelemetryFrame

FEATURES: tuple[str, ...] = (
    "cpu",
    "memory",
    "latency_ms",
    "packet_loss",
    "throughput_mbps",
    "prb_utilization",
)
WINDOW_LENGTH = 12


@dataclass(frozen=True)
class Window:
    node_id: str
    slice_id: str
    values: np.ndarray  # (length, 6), NaN where a metric is missing
    timestamps: tuple[datetime, ...]
    interval_s: float | None
    gaps: int  # steps whose spacing is larger than expected

    @property
    def length(self) -> int:
        return self.values.shape[0]

    @property
    def start(self) -> datetime:
        return self.timestamps[0]

    @property
    def end(self) -> datetime:
        return self.timestamps[-1]

    @property
    def mask(self) -> np.ndarray:
        """True where a real value exists."""
        return ~np.isnan(self.values)

    @property
    def missing_fraction(self) -> float:
        return float(np.isnan(self.values).mean())

    def valid_counts(self) -> np.ndarray:
        return self.mask.sum(axis=0)


def frame_vector(frame: TelemetryFrame) -> np.ndarray:
    """The six features of one frame in canonical order; None becomes NaN."""
    out = np.empty(len(FEATURES), dtype=float)
    for i, name in enumerate(FEATURES):
        v = getattr(frame.metrics, name).value
        out[i] = np.nan if v is None else v
    return out


def _dedupe_sorted(frames: Iterable[TelemetryFrame]) -> list[TelemetryFrame]:
    """Chronological order; a repeated timestamp keeps the first frame seen."""
    seen: dict[datetime, TelemetryFrame] = {}
    for f in frames:
        seen.setdefault(f.timestamp, f)
    return [seen[t] for t in sorted(seen)]


def make_window(
    frames: list[TelemetryFrame], *, interval_s: float | None = None, max_gap_factor: float = 1.5
) -> Window:
    """Build a window from already ordered frames of a single node."""
    if not frames:
        raise ValueError("a window needs at least one frame")
    node_ids = {f.node_id for f in frames}
    if len(node_ids) != 1:
        raise ValueError(f"a window holds one node, got {sorted(node_ids)}")
    ts = tuple(f.timestamp for f in frames)
    if interval_s is None and len(ts) > 1:
        deltas = sorted((b - a).total_seconds() for a, b in zip(ts, ts[1:], strict=False))
        interval_s = deltas[len(deltas) // 2]  # median spacing
    gaps = 0
    if interval_s:
        gaps = sum(
            1
            for a, b in zip(ts, ts[1:], strict=False)
            if (b - a).total_seconds() > max_gap_factor * interval_s
        )
    return Window(
        node_id=frames[0].node_id,
        slice_id=frames[0].slice_id,
        values=np.vstack([frame_vector(f) for f in frames]),
        timestamps=ts,
        interval_s=interval_s,
        gaps=gaps,
    )


def build_windows(
    frames: Iterable[TelemetryFrame],
    length: int = WINDOW_LENGTH,
    *,
    interval_s: float | None = None,
    max_gap_factor: float = 1.5,
) -> dict[str, Window]:
    """Latest complete-length window per node. Nodes with fewer than `length` frames are omitted."""
    by_node: dict[str, list[TelemetryFrame]] = defaultdict(list)
    for f in frames:
        by_node[f.node_id].append(f)
    out: dict[str, Window] = {}
    for node_id, fs in by_node.items():
        ordered = _dedupe_sorted(fs)
        if len(ordered) >= length:
            out[node_id] = make_window(
                ordered[-length:], interval_s=interval_s, max_gap_factor=max_gap_factor
            )
    return out


def sliding_windows(
    frames: Iterable[TelemetryFrame],
    length: int = WINDOW_LENGTH,
    *,
    stride: int = 1,
    interval_s: float | None = None,
    max_gap_factor: float = 1.5,
) -> Iterator[Window]:
    """Every window of one node, oldest first (evaluation and Stage 4 training)."""
    ordered = _dedupe_sorted(frames)
    for end in range(length, len(ordered) + 1, stride):
        yield make_window(
            ordered[end - length : end], interval_s=interval_s, max_gap_factor=max_gap_factor
        )


def ffill_array(values: np.ndarray, max_gap: int = 2) -> np.ndarray:
    """Forward-fill at most `max_gap` consecutive missing steps per column; the rest stays NaN."""
    filled = values.copy()
    for j in range(filled.shape[1]):
        last_real = -1
        for i in range(filled.shape[0]):
            if not np.isnan(values[i, j]):
                last_real = i
            elif last_real >= 0 and i - last_real <= max_gap:
                filled[i, j] = values[last_real, j]
    return filled


def ffill_for_model(window: Window, max_gap: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Model input only: forward-fill at most `max_gap` consecutive missing steps.

    Returns (filled, mask) where mask is True for real values. Anything still missing stays NaN.
    The result is never stored or shown as telemetry (T6).
    """
    return ffill_array(window.values, max_gap), window.mask
