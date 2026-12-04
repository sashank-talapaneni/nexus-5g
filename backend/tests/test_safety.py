"""Safety gate: every constraint at, below and above its boundary (T10, roadmap 13.3).

Per constraint: at least 4 violating cases. Overall: at least 8 valid cases, which must be accepted.
"""

import pytest

from app.config_loader import load_safety
from app.schemas.enums import ActionName as A
from app.schemas.enums import FaultType as F
from app.schemas.enums import RiskClass, SafetyDecision
from tests.helpers3 import CATALOGUE, diag, gate

NAMES = ["Confidence", "Risk class", "Blast radius", "Downtime", "Uncertainty", "Action valid"]


def check(result, name):
    return next(c for c in result.checks if c.name == name)


def test_gate_returns_one_result_per_constraint_with_value_limit_pass_reason():
    r = gate().evaluate(diag(), interval_width=0.1)
    assert [c.name for c in r.checks] == NAMES
    for c in r.checks:
        assert c.value is not None and c.limit is not None and c.reason
    assert r.decision == SafetyDecision.PERMITTED and r.failed_checks == []
    assert r.summary == "All 6 checks passed"


def test_thresholds_come_from_config_not_code():
    cfg = load_safety()
    assert (cfg.min_confidence, cfg.max_blast_radius, cfg.max_downtime_s) == (0.70, 4, 10)
    strict = gate(min_confidence=0.95).evaluate(diag(confidence=0.9))
    assert check(strict, "Confidence").passed is False


# ---- confidence: pass at or above 0.70 ----------------------------------------------------
@pytest.mark.parametrize("conf", [0.0, 0.3, 0.69, 0.699])
def test_confidence_below_limit_is_a_violation(conf):
    r = gate().evaluate(diag(confidence=conf))
    assert not check(r, "Confidence").passed and r.decision == SafetyDecision.ESCALATED
    assert "Confidence" in r.failed_checks


@pytest.mark.parametrize("conf", [0.70, 0.71, 0.9, 1.0])
def test_confidence_at_or_above_limit_passes(conf):
    assert check(gate().evaluate(diag(confidence=conf)), "Confidence").passed


# ---- risk class: only low is allowed -------------------------------------------------------
@pytest.mark.parametrize(
    ("action", "claimed"),
    [
        (A.MIGRATE_WORKLOAD, RiskClass.HIGH),
        (A.REROUTE_SLICE, RiskClass.MEDIUM),
        (A.SCALE_CAPACITY, RiskClass.HIGH),  # provider claims high for a low-risk action
        (A.ALTERNATE_PATH, RiskClass.MEDIUM),
        (A.MIGRATE_WORKLOAD, RiskClass.LOW),  # provider cannot lower the catalogue risk
        (A.REROUTE_SLICE, RiskClass.LOW),
    ],
)
def test_risk_above_low_is_a_violation(action, claimed):
    r = gate().evaluate(diag(action, risk=claimed, fault=F.CONGESTION))
    assert not check(r, "Risk class").passed and "Risk class" in r.failed_checks


@pytest.mark.parametrize("action", [A.SCALE_CAPACITY, A.ALTERNATE_PATH, A.LOW_LATENCY_ROUTE])
def test_low_risk_actions_pass_the_risk_check(action):
    assert check(gate().evaluate(diag(action)), "Risk class").passed


def test_risk_limit_can_be_relaxed_in_config():
    relaxed = gate(required_risk=RiskClass.MEDIUM).evaluate(diag(A.REROUTE_SLICE))
    assert check(relaxed, "Risk class").passed


# ---- blast radius: computed from the topology ----------------------------------------------
@pytest.mark.parametrize(
    ("action", "node", "expected_radius"),
    [
        (A.ALTERNATE_PATH, "router_1", 9),  # shared fabric: three routers, three UPFs, three apps
        (A.ALTERNATE_PATH, "router_3", 9),
        (A.ALTERNATE_PATH, "gnb_1", 10),
        (A.SCALE_CAPACITY, "gnb_2", 10),
    ],
)
def test_blast_radius_above_limit_is_a_violation(action, node, expected_radius):
    assert CATALOGUE.blast_radius(action, node) == expected_radius
    r = gate().evaluate(diag(action, node=node, fault=F.CONGESTION))
    c = check(r, "Blast radius")
    assert not c.passed and c.value == expected_radius
    assert f"Blast radius {expected_radius} exceeds 4" in c.reason
    assert "Blast radius" in r.failed_checks


@pytest.mark.parametrize(
    ("action", "node", "limit", "ok"),
    [
        (A.SCALE_CAPACITY, "upf_1", 2, True),  # exactly at the limit: upf_1 + app_1
        (A.SCALE_CAPACITY, "upf_1", 3, True),  # below
        (A.SCALE_CAPACITY, "upf_1", 1, False),  # above
        (A.SCALE_CAPACITY, "app_1", 1, True),  # at: app_1 only
        (A.SCALE_CAPACITY, "app_1", 0, False),
        (A.ALTERNATE_PATH, "router_2", 9, True),
        (A.ALTERNATE_PATH, "router_2", 8, False),
        (A.LOW_LATENCY_ROUTE, "router_2", 1, True),  # node scope touches one node
    ],
)
def test_blast_radius_boundary_follows_the_configured_limit(action, node, limit, ok):
    fault = F.LATENCY_SPIKE if action == A.LOW_LATENCY_ROUTE else F.CONGESTION
    r = gate(max_blast_radius=limit).evaluate(diag(action, node=node, fault=fault))
    assert check(r, "Blast radius").passed is ok


def test_router_fault_escalates_because_of_topology_not_a_flag():
    d = diag(A.ALTERNATE_PATH, node="router_1", fault=F.CONGESTION)
    r = gate().evaluate(d)
    assert r.decision == SafetyDecision.ESCALATED and r.failed_checks == ["Blast radius"]
    # the same action on a leaf node is fine: only the topology changed
    assert (
        gate().evaluate(diag(A.SCALE_CAPACITY, node="app_1")).decision == SafetyDecision.PERMITTED
    )


# ---- downtime ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("action", "limit"),
    [
        (A.MIGRATE_WORKLOAD, 10),  # 25 s against the real limit
        (A.SCALE_CAPACITY, 3),  # 4 s
        (A.SCALE_CAPACITY, 3.99),
        (A.REROUTE_SLICE, 5),  # 6 s
        (A.ALTERNATE_PATH, 1),  # 2 s
    ],
)
def test_downtime_above_limit_is_a_violation(action, limit):
    fault = F.VNF_DEGRADATION if action == A.MIGRATE_WORKLOAD else F.CONGESTION
    r = gate(max_downtime_s=limit).evaluate(diag(action, node="app_1", fault=fault))
    assert not check(r, "Downtime").passed and "Downtime" in r.failed_checks


@pytest.mark.parametrize(
    ("action", "limit"),
    [
        (A.SCALE_CAPACITY, 4),  # exactly at the limit
        (A.SCALE_CAPACITY, 4.01),
        (A.SCALE_CAPACITY, 10),
        (A.ALTERNATE_PATH, 2),
        (A.LOW_LATENCY_ROUTE, 1),
        (A.MIGRATE_WORKLOAD, 25),
    ],
)
def test_downtime_at_or_below_limit_passes(action, limit):
    r = gate(max_downtime_s=limit).evaluate(diag(action, node="app_1", fault=F.CPU_OVERLOAD))
    assert check(r, "Downtime").passed


# ---- uncertainty ---------------------------------------------------------------------------
@pytest.mark.parametrize("width", [0.31, 0.5, 0.9, 1.0])
def test_interval_wider_than_limit_is_a_violation(width):
    r = gate().evaluate(diag(), interval_width=width)
    assert not check(r, "Uncertainty").passed and "Uncertainty" in r.failed_checks


def test_a_wide_interval_injected_into_an_otherwise_safe_case_escalates_it():
    """Stage 8: the live intervals are almost points, so the check is exercised by injection."""
    narrow = gate().evaluate(diag(), interval_width=0.001)
    wide = gate().evaluate(diag(), interval_width=0.62)
    assert narrow.decision == SafetyDecision.PERMITTED and narrow.failed_checks == []
    assert wide.decision == SafetyDecision.ESCALATED and wide.failed_checks == ["Uncertainty"]
    assert "Interval width 0.62 exceeds 0.30" in wide.summary


@pytest.mark.parametrize("width", [0.0, 0.1, 0.29, 0.30])
def test_interval_within_limit_passes(width):
    assert check(gate().evaluate(diag(), interval_width=width), "Uncertainty").passed


def test_missing_interval_follows_configured_policy_and_says_so():
    skip = check(gate(on_missing_interval="skip").evaluate(diag()), "Uncertainty")
    assert skip.passed and skip.value == "unavailable" and "unavailable" in skip.reason
    closed = gate(on_missing_interval="fail").evaluate(diag())
    assert not check(closed, "Uncertainty").passed and closed.decision == SafetyDecision.ESCALATED


# ---- action validity -----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("action", "fault"),
    [
        (A.MIGRATE_WORKLOAD, F.LATENCY_SPIKE),
        (A.SCALE_CAPACITY, F.PACKET_LOSS),
        (A.LOW_LATENCY_ROUTE, F.CPU_OVERLOAD),
        (A.REROUTE_SLICE, F.VNF_DEGRADATION),
        (A.SCALE_CAPACITY, None),  # fault unknown
    ],
)
def test_action_not_valid_for_the_fault_is_a_violation(action, fault):
    r = gate().evaluate(diag(action, node="app_1", fault=fault))
    assert not check(r, "Action valid").passed and "Action valid" in r.failed_checks


def test_output_that_failed_validation_is_never_trusted():
    r = gate().evaluate(diag(validated=False))
    c = check(r, "Action valid")
    assert not c.passed and "failed validation" in c.reason
    assert r.decision == SafetyDecision.ESCALATED


# ---- valid cases: accepted -----------------------------------------------------------------
VALID = [
    (F.CONGESTION, "upf_1"),
    (F.CONGESTION, "upf_2"),
    (F.CONGESTION, "upf_3"),
    (F.CONGESTION, "app_2"),
    (F.CPU_OVERLOAD, "upf_1"),
    (F.CPU_OVERLOAD, "app_1"),
    (F.CPU_OVERLOAD, "app_3"),
    (F.PACKET_LOSS, "upf_2"),
    (F.LATENCY_SPIKE, "gnb_1"),
    (F.LATENCY_SPIKE, "router_2"),
    (F.LATENCY_SPIKE, "upf_3"),
    (F.LATENCY_SPIKE, "app_1"),
]


@pytest.mark.parametrize(("fault", "node"), VALID)
def test_valid_recommendation_is_permitted(fault, node):
    ntype = CATALOGUE.graph.types[node]
    action = CATALOGUE.recommend(fault, ntype)
    r = gate().evaluate(diag(action, node=node, fault=fault, confidence=0.85), interval_width=0.12)
    assert r.decision == SafetyDecision.PERMITTED, r.summary
    assert all(c.passed for c in r.checks) and r.failed_checks == []


def test_multiple_failures_are_all_named_with_the_first_reason_up_front():
    r = gate().evaluate(
        diag(A.MIGRATE_WORKLOAD, node="upf_2", fault=F.VNF_DEGRADATION, risk=RiskClass.HIGH)
    )
    assert r.failed_checks == ["Risk class", "Downtime"]
    assert r.summary.startswith("Action risk high is above the allowed low")
    assert "Also failed: Downtime" in r.summary


def test_every_failed_check_states_its_exact_reason_not_just_its_name():
    # a model may call a shared-router action medium risk; the blast radius figure must still show
    r = gate().evaluate(
        diag(A.ALTERNATE_PATH, node="router_1", risk=RiskClass.MEDIUM), interval_width=0.1
    )
    assert r.failed_checks == ["Risk class", "Blast radius"]
    assert r.summary.startswith("Action risk medium is above the allowed low")
    assert "Also failed: Blast radius" in r.summary
    assert "Blast radius 9 exceeds 4" in r.summary
