"""Action simulator and effects.yaml (T44): estimates only, always labelled simulated."""

import pytest

from app.config_loader import load_effects
from app.diagnosis.simulator import simulate_action
from app.schemas.enums import ActionName, FaultType, NodeType
from app.schemas.safety import ActionSimulation
from tests.helpers3 import CATALOGUE

BEFORE = {
    "cpu": 0.8,
    "memory": 0.6,
    "latency_ms": 40.0,
    "packet_loss": 0.08,
    "throughput_mbps": 150.0,
    "prb_utilization": 0.95,
}


def test_effects_config_is_complete_and_recommendations_are_valid():
    cfg = load_effects()
    assert set(cfg.actions) == set(ActionName)
    for fault in FaultType:
        for ntype in NodeType:
            assert fault in cfg.actions[cfg.recommendations[fault][ntype]].valid_for
    assert all(spec.assumptions for spec in cfg.actions.values())


@pytest.mark.parametrize("action", list(ActionName))
def test_every_action_improves_the_degraded_metrics_and_is_labelled_simulated(action):
    sim = simulate_action(CATALOGUE, "INC-001", action, BEFORE)
    assert sim.simulated is True and sim.action == action
    assert sim.assumptions and "Simulated estimate" in sim.assumptions[-1]
    assert sim.before["latency_ms"] == 40.0 and sim.after["latency_ms"] < 40.0
    if "throughput_mbps" in sim.after:
        assert sim.after["throughput_mbps"] > 150.0
    if "packet_loss" in sim.after:
        assert sim.after["packet_loss"] < 0.08
    for k, v in sim.after.items():
        assert v is not None and v >= 0
        if k in ("cpu", "memory", "packet_loss", "prb_utilization"):
            assert v <= 1.0


def test_missing_metrics_stay_missing_never_invented():
    before = {**BEFORE, "latency_ms": None}
    sim = simulate_action(CATALOGUE, "INC-001", ActionName.SCALE_CAPACITY, before)
    assert sim.before["latency_ms"] is None and sim.after["latency_ms"] is None


def test_fractions_are_clamped_and_json_marks_it_simulated():
    sim = simulate_action(CATALOGUE, "INC-001", ActionName.SCALE_CAPACITY, {**BEFORE, "cpu": 1.0})
    assert sim.after["cpu"] <= 1.0
    assert ActionSimulation.model_validate_json(sim.model_dump_json()).simulated is True


def test_simulated_flag_cannot_be_false():
    with pytest.raises(ValueError):
        ActionSimulation(
            incident_id="INC-001",
            action=ActionName.SCALE_CAPACITY,
            before={},
            after={},
            assumptions=["x"],
            risk="low",
            simulated=False,
        )


def test_simulator_is_pure_and_deterministic():
    a = simulate_action(CATALOGUE, "INC-001", ActionName.ALTERNATE_PATH, BEFORE)
    b = simulate_action(CATALOGUE, "INC-001", ActionName.ALTERNATE_PATH, BEFORE)
    assert a == b and BEFORE["latency_ms"] == 40.0  # input untouched
