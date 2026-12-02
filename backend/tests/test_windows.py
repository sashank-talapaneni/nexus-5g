import random

import numpy as np
import pytest

from app.detect.windows import (
    FEATURES,
    WINDOW_LENGTH,
    build_windows,
    ffill_for_model,
    frame_vector,
    make_window,
    sliding_windows,
)
from app.schemas.telemetry import Metric, TelemetryFrame, TelemetryMetrics
from tests.helpers import make_sim


def frames_of(node: str, n: int = 14):
    sim = make_sim()
    out = []
    for _ in range(n):
        out.extend(f for f in sim.step() if f.node_id == node)
    return out


def with_missing(frame: TelemetryFrame, *names: str) -> TelemetryFrame:
    metrics = frame.metrics.model_dump()
    for n in names:
        metrics[n] = {"value": None, "quality": "unavailable"}
    return frame.model_copy(update={"metrics": TelemetryMetrics.model_validate(metrics)})


def test_feature_order_is_fixed():
    assert FEATURES == (
        "cpu",
        "memory",
        "latency_ms",
        "packet_loss",
        "throughput_mbps",
        "prb_utilization",
    )
    assert WINDOW_LENGTH == 12


def test_vector_follows_feature_order():
    m = {
        name: Metric(value=float(i + 1) / 10, quality="measured")
        for i, name in enumerate(["cpu", "memory", "latency_ms", "packet_loss", "throughput_mbps"])
    }
    m["prb_utilization"] = Metric(value=0.6, quality="measured")
    # latency and throughput must be valid non-negative numbers
    frame = frames_of("upf_1", 1)[0].model_copy(update={"metrics": TelemetryMetrics(**m)})
    assert frame_vector(frame).tolist() == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]


def test_window_is_latest_twelve_in_chronological_order():
    frames = frames_of("upf_1", 15)
    random.Random(1).shuffle(frames)
    w = build_windows(frames)["upf_1"]
    assert w.length == 12
    assert list(w.timestamps) == sorted(w.timestamps)
    assert w.end == max(f.timestamp for f in frames)
    assert w.gaps == 0 and w.interval_s == 5.0


def test_fewer_than_twelve_frames_gives_no_window():
    assert build_windows(frames_of("upf_1", 11)) == {}


def test_duplicate_timestamp_keeps_first_frame():
    frames = frames_of("upf_1", 12)
    dup = with_missing(frames[3], "cpu")
    w = build_windows([*frames, dup])["upf_1"]
    assert not np.isnan(w.values[3, 0])  # the original cpu value, not the duplicate's null


def test_missing_value_is_nan_and_never_filled():
    frames = frames_of("upf_1", 12)
    frames[5] = with_missing(frames[5], "cpu", "latency_ms")
    w = make_window(frames)
    assert np.isnan(w.values[5, FEATURES.index("cpu")])
    assert np.isnan(w.values[5, FEATURES.index("latency_ms")])
    assert w.valid_counts()[FEATURES.index("cpu")] == 11
    assert w.missing_fraction == pytest.approx(2 / (12 * 6))
    assert not w.mask[5, 0] and w.mask[5, 1]


def test_gap_is_detected():
    frames = frames_of("upf_1", 14)
    del frames[6]
    w = build_windows(frames)["upf_1"]
    assert w.gaps == 1


def test_model_forward_fill_is_limited_and_does_not_touch_the_window():
    frames = frames_of("upf_1", 12)
    for i in (4, 5, 6):  # three missing steps in a row
        frames[i] = with_missing(frames[i], "cpu")
    w = make_window(frames)
    filled, mask = ffill_for_model(w, max_gap=2)
    assert not np.isnan(filled[4, 0]) and not np.isnan(filled[5, 0])
    assert np.isnan(filled[6, 0])  # the third step stays missing
    assert filled[4, 0] == w.values[3, 0]
    assert mask[3, 0] and not mask[4, 0]
    assert np.isnan(w.values[4, 0])  # the window itself keeps the gap


def test_sliding_windows_cover_every_position():
    ws = list(sliding_windows(frames_of("upf_1", 20)))
    assert len(ws) == 20 - 12 + 1
    assert ws[0].end < ws[-1].end


def test_window_needs_a_single_node():
    mixed = [frames_of("upf_1", 1)[0], frames_of("app_1", 1)[0]]
    with pytest.raises(ValueError):
        make_window(mixed)
