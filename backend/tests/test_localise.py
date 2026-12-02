from datetime import timedelta

import pytest

from app.detect.localise import Episode, Obs, highest_risk_baseline, localise, update_episode
from app.sim.scenarios import load_all, run_scenario
from tests.helpers import GRAPH, SCORING, T0, make_engine

LOC = SCORING.localisation
FAULT_SCENARIOS = [s for s in load_all() if s.faults]


def obs(t: float, score: float, resource: float = 0.0) -> Obs:
    return Obs(T0 + timedelta(seconds=t), score, resource)


def test_onset_is_interpolated_between_ticks():
    ep = update_episode(None, obs(0, 0.1), obs(5, 0.7), 0.3)
    assert ep is not None
    assert (ep.onset - T0).total_seconds() == pytest.approx(5 * (0.3 - 0.1) / 0.6)


def test_episode_survives_a_dip_and_ends_after_quiet_ticks():
    ep = update_episode(None, obs(0, 0.0), obs(5, 0.8), 0.3)
    ep = update_episode(ep, obs(5, 0.8), obs(10, 0.1), 0.3)
    assert ep.open and ep.peak == 0.8
    onset = ep.onset
    ep = update_episode(ep, obs(10, 0.1), obs(15, 0.9), 0.3)  # back above: same episode
    assert ep.onset == onset and ep.peak == 0.9 and ep.below_ticks == 0
    for k in range(3):
        ep = update_episode(ep, obs(15 + 5 * k, 0.1), obs(20 + 5 * k, 0.1), 0.3)
    assert not ep.open
    ep2 = update_episode(ep, obs(35, 0.1), obs(40, 0.9), 0.3)
    assert ep2.onset > onset  # a later run starts a fresh episode


def episode(onset_s: float, peak: float, resource: float = 0.0) -> Episode:
    t = T0 + timedelta(seconds=onset_s)
    return Episode(t, peak, resource, None, T0 + timedelta(seconds=60))


def test_earlier_onset_wins_even_when_downstream_is_louder():
    eps = {"upf_1": episode(0, 0.8), "app_1": episode(6, 0.99)}
    res = localise("app_1", eps, GRAPH, LOC, T0 + timedelta(seconds=60), 5.0)
    assert res.detected_node == "app_1"  # where the alert fired is kept separate
    assert res.top == "upf_1"
    assert res.ranked[0].rank == 1 and res.ranked[1].rank == 2
    assert highest_risk_baseline(eps)[0] == "app_1"  # the baseline is fooled
    assert any("Earliest" in e for e in res.ranked[0].evidence)


def test_position_and_local_resource_break_a_tied_onset():
    eps = {"router_1": episode(0, 0.8), "upf_1": episode(0, 0.8, resource=1.0)}
    res = localise("router_1", eps, GRAPH, LOC, T0 + timedelta(seconds=60), 5.0)
    assert res.top == "upf_1"
    assert any("Resource metric" in e for e in res.ranked[0].evidence)


def test_no_anomalous_nodes_gives_empty_ranking():
    res = localise("upf_1", {}, GRAPH, LOC, T0, 5.0)
    assert res.ranked == [] and res.top is None and res.anomalous_nodes == []


def test_stale_and_far_episodes_are_not_candidates():
    old = Episode(T0, 0.9, 0.0, None, T0 - timedelta(hours=1))
    now = T0 + timedelta(seconds=30)
    res = localise("upf_1", {"upf_1": episode(0, 0.9), "app_3": old}, GRAPH, LOC, now, 5.0)
    assert res.anomalous_nodes == ["upf_1"]


@pytest.mark.parametrize("scenario", FAULT_SCENARIOS, ids=lambda s: s.name)
def test_known_scenarios_localise_to_the_injected_node(scenario):
    ticks, gts = run_scenario(scenario, GRAPH.topology)
    engine = make_engine()
    opened_at = None
    ranked = None
    for i, frames in enumerate(ticks):
        res = engine.process_tick(frames)
        if opened_at is None and any(e.kind == "opened" for e in res.incident_events):
            opened_at = i
        if opened_at is not None and i == opened_at + 4:
            inc = engine.incidents.incidents["INC-001"]
            ranked = [c.node_id for c in inc.localisation.ranked]
            break
    assert opened_at is not None, "an incident must open"
    truth = gts[0].node_id
    assert ranked[0] == truth, f"expected {truth}, ranked {ranked[:3]}"


def test_masked_downstream_keeps_detected_and_ranked_separate():
    scenario = next(s for s in FAULT_SCENARIOS if s.name == "downstream_masked")
    ticks, _ = run_scenario(scenario, GRAPH.topology)
    engine = make_engine()
    for frames in ticks[:50]:
        engine.process_tick(frames)
    inc = engine.incidents.incidents["INC-001"]
    assert inc.node_id == inc.localisation.detected_node  # detected node never changes
    assert inc.localisation.top == "upf_1"
    assert inc.title.startswith("Anomaly localised at upf_1")
    assert inc.graph_context is not None and inc.graph_context.node_id == "upf_1"
