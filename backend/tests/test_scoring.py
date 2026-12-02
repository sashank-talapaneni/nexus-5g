import numpy as np

from app.config_loader import load_scoring, load_sla
from app.detect.scoring import (
    HeuristicScorer,
    NodeBaseline,
    ThresholdScorer,
)
from app.detect.windows import make_window
from app.schemas.enums import Mechanism
from app.schemas.telemetry import TelemetryMetrics
from tests.helpers import SCORING, inject, make_engine, make_sim, run_ticks, warm


def test_quiet_network_scores_low_with_mechanism_label():
    _, engine = warm(ticks=60)
    assert len(engine.latest) == 12
    assert max(p.score for p in engine.latest.values()) < 0.2
    for p in engine.latest.values():
        assert p.mechanism == Mechanism.HEURISTIC_FALLBACK
        assert p.window is not None and p.window.length == 12
        assert p.calibration_status.value == "unavailable"  # never invented (Stage 4 adds it)


def test_no_prediction_while_warming_up():
    sim, engine = make_sim(), make_engine()
    res = run_ticks(sim, engine, 10)
    assert all(not r.predictions for r in res)
    assert engine.info().warming_up
    assert "Warming up" in (engine.node_note("upf_1") or "")


def test_scorer_returns_none_without_baseline():
    sim = make_sim()
    frames = [f for _ in range(12) for f in sim.step() if f.node_id == "upf_1"]
    assert HeuristicScorer(SCORING).score(make_window(frames), None) is None


def test_fault_raises_score_and_names_the_metrics():
    sim, engine = warm(ticks=40)
    inject(sim, "congestion", "upf_1", 0.8)
    run_ticks(sim, engine, 5)
    p = engine.latest["upf_1"]
    assert p.score > 0.9
    top = [f.metric for f in p.features[:3]]
    assert "latency_ms" in top
    assert abs(sum(f.contribution for f in p.features) - 1.0) < 0.01
    assert engine.latest["upf_3"].score < 0.3  # a different slice stays quiet


def test_missing_metrics_are_ignored_not_invented():
    sim, engine = warm(ticks=40)
    inject(sim, "congestion", "upf_1", 0.9)
    frames = []
    for _ in range(6):
        frames = sim.step()
        for i, f in enumerate(frames):
            if f.node_id == "upf_1":
                metrics = f.metrics.model_dump()
                metrics["throughput_mbps"] = {"value": None, "quality": "unavailable"}
                frames[i] = f.model_copy(
                    update={"metrics": TelemetryMetrics.model_validate(metrics)}
                )
        engine.process_tick(frames)
    p = engine.latest["upf_1"]
    assert p.score > 0.9  # latency, loss and prb still show the fault
    assert "throughput_mbps" not in [f.metric for f in p.features]


def test_too_few_scorable_metrics_means_no_score():
    sim, engine = warm(ticks=40)
    for _ in range(12):
        frames = sim.step()
        for i, f in enumerate(frames):
            if f.node_id == "upf_1":
                metrics = f.metrics.model_dump()
                for name in ("cpu", "memory", "latency_ms", "packet_loss"):
                    metrics[name] = {"value": None, "quality": "unavailable"}
                frames[i] = f.model_copy(
                    update={"metrics": TelemetryMetrics.model_validate(metrics)}
                )
        engine.process_tick(frames)
    assert "upf_1" not in engine.latest
    assert engine.node_note("upf_1") == "Too many missing metrics to score"
    assert "upf_2" in engine.latest  # other nodes are unaffected


def test_weights_come_from_config():
    sim, engine = warm(ticks=40)
    inject(sim, "latency_spike", "router_1", 0.9)
    run_ticks(sim, engine, 4)
    node = engine.nodes["router_1"]
    window = make_window(list(node.frames), interval_s=5.0)
    stats = node.baseline.stats()
    base = HeuristicScorer(SCORING).analyse(window, stats)
    cfg = load_scoring()
    cfg.heuristic.weights["latency_ms"] = 0.0
    muted = HeuristicScorer(cfg).analyse(window, stats)
    assert base.score > muted.score
    assert muted.parts["latency_ms"] == 0.0


def test_baseline_floor_stops_a_flat_metric_dividing_by_zero():
    cfg = SCORING.baseline
    b = NodeBaseline(cfg)
    for _ in range(cfg.min_ticks):
        b.add(np.array([0.3, 0.4, 10.0, 0.002, 500.0, 0.5]))  # perfectly flat
    stats = b.stats()
    assert stats is not None and (stats.std > 0).all()
    assert stats.n == cfg.min_ticks


def test_threshold_baseline_is_static_and_labelled():
    scorer = ThresholdScorer(SCORING, load_sla())
    sim = make_sim()
    quiet = scorer.score(make_window(_node_frames(sim, "upf_2")), None)
    assert quiet is not None and quiet.score == 0.0
    inject(sim, "latency_spike", "upf_2", 1.0)
    loud = scorer.score(make_window(_node_frames(sim, "upf_2")), None)
    assert loud.score == 1.0  # URLLC latency limit is 10 ms
    assert [f.metric for f in loud.features] == ["latency_ms"]
    assert loud.mechanism == Mechanism.HEURISTIC_FALLBACK
    assert loud.model_id == "threshold_baseline_v1"


def _node_frames(sim, node, steps=12):
    frames = []
    for _ in range(steps):
        frames.extend(f for f in sim.step() if f.node_id == node)
    return frames
