"""Orchestrator, audit persistence, API and the golden path (Stage 3 gate, T14)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.demo import run_demo
from app.main import create_app
from app.settings import Settings
from app.sim.scenarios import load_by_name
from tests.test_detect_api import inject_upf_congestion, step, warmed


def inject(client, kind, node, severity=0.8):
    r = client.post(
        "/api/sim/inject",
        json={"fault_type": kind, "node_id": node, "severity": severity, "duration_s": 250},
    )
    assert r.status_code == 200


def decisions(client, **params):
    """Decisions that were acted on; the early provisional records (T95) are tested separately."""
    rows = client.get("/api/audit/decisions", params=params).json()["decisions"]
    return [r for r in rows if r["stage"] != "provisional"]


def everything(client, **params):
    return client.get("/api/audit/decisions", params=params).json()["decisions"]


# ---- golden path: inject UPF congestion, end with a stored audit record -----------------------
def test_golden_path_upf_congestion_ends_in_a_stored_audit_record(client: TestClient):
    warmed(client)
    assert decisions(client) == []
    inject_upf_congestion(client)
    step(client, 14)

    inc = client.get("/api/incidents/INC-001").json()
    assert inc["status"] == "simulated"
    assert inc["title"] == "UPF congestion at upf_1 (eMBB)"
    assert inc["fault_type"] == "congestion"
    d = inc["diagnosis"]
    assert d["recommended_action"] == "scale_capacity" and d["provider"] == "offline"
    assert (
        d["provider_label"] == "Offline rules"
        and d["confidence_label"] == "confidence, not calibrated"
    )
    assert d["validation_passed"] and not d["requires_human_review"]
    gate = inc["safety_result"]
    assert (
        gate["decision"] == "permitted" and len(gate["checks"]) == 6 and gate["failed_checks"] == []
    )
    sim = inc["simulation"]
    assert sim["simulated"] is True and sim["after"]["latency_ms"] < sim["before"]["latency_ms"]
    assert (
        inc["graph_context"]["node_id"] == "upf_1"
        and inc["localisation"]["ranked"][0]["node_id"] == "upf_1"
    )

    rows = decisions(client, incident="INC-001")
    assert len(rows) == 1
    rec = rows[0]
    assert rec["incident_id"] == "INC-001" and rec["stage"] == "confirmed"
    early = [r for r in everything(client, incident="INC-001") if r["stage"] == "provisional"]
    assert [r["id"] for r in early] == ["AUD-0001"] and rec["amends"] == "AUD-0001"
    assert rec["id"] == "AUD-0002" and early[0]["simulation"] is None
    assert rec["action"] == "scale_capacity" and rec["decision"] == "permitted"
    assert rec["reason"] and rec["timestamp"].endswith("Z") and len(rec["constraints"]) == 6
    assert rec["diagnosis"]["root_cause"] == d["root_cause"]
    assert rec["mechanism"] == "heuristic_fallback" and rec["diagnosis_label"] == "Offline rules"
    assert rec["simulation"]["simulated"] is True

    kinds = [
        e["event_type"] for e in client.get("/api/audit/events?incident=INC-001").json()["events"]
    ]
    assert {
        "alert_raised",
        "incident_opened",
        "diagnosis_created",
        "safety_evaluated",
        "action_simulated",
    } <= set(kinds)


def test_diagnosis_is_not_repeated_every_tick(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 30)
    assert len(decisions(client)) == 1


def test_nothing_is_diagnosed_before_the_localisation_settles(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 2)
    incs = client.get("/api/incidents").json()["incidents"]
    assert incs and incs[0]["diagnosis"] is None and incs[0]["status"] == "open"
    assert decisions(client) == []


# ---- Demo B: unsafe action rejected with the exact reason ---------------------------------------
def test_demo_b_shared_router_fault_is_escalated_with_the_exact_reason(client: TestClient):
    warmed(client)
    inject(client, "congestion", "router_1", 0.9)
    step(client, 14)
    inc = client.get("/api/incidents/INC-001").json()
    assert inc["status"] == "escalated" and inc["simulation"] is None
    gate = inc["safety_result"]
    assert gate["decision"] == "escalated" and gate["failed_checks"] == ["Blast radius"]
    check = next(c for c in gate["checks"] if c["name"] == "Blast radius")
    assert check["value"] == 9 and check["limit"] == "≤ 4" and check["passed"] is False
    assert check["reason"].startswith("Blast radius 9 exceeds 4")
    assert gate["summary"].startswith("Blast radius 9 exceeds 4")
    assert [c["name"] for c in gate["checks"] if c["passed"]] == [
        "Confidence",
        "Risk class",
        "Downtime",
        "Uncertainty",
        "Action valid",
    ]
    rec = decisions(client, incident="INC-001")[0]
    assert rec["decision"] == "escalated" and rec["failed_checks"] == ["Blast radius"]
    assert rec["simulation"] is None and rec["reason"].startswith("Blast radius 9 exceeds 4")
    kinds = {
        e["event_type"] for e in client.get("/api/audit/events?incident=INC-001").json()["events"]
    }
    assert "escalated_to_human" in kinds and "action_simulated" not in kinds
    assert [d["decision"] for d in decisions(client, decision="escalated")] == ["escalated"]
    assert decisions(client, decision="permitted") == []


@pytest.mark.parametrize("name", ["congestion_upf1", "shared_router_fault"])
def test_scenario_replay_matches_expected_outputs(client: TestClient, name):
    result = run_demo(client, load_by_name(name))
    assert result.ok, result.mismatches
    assert result.decisions and result.incident["id"] == "INC-001"


def test_scenario_replay_reports_a_mismatch_honestly(client: TestClient):
    scenario = load_by_name("congestion_upf1")
    scenario.expected = {**scenario.expected, "decision": "escalated", "blast_radius": 9}
    result = run_demo(client, scenario)
    assert not result.ok and any("decision" in m for m in result.mismatches)


# ---- audit store ------------------------------------------------------------------------------
def test_audit_survives_a_restart_and_is_append_only(settings: Settings):
    c1 = TestClient(create_app(settings))
    warmed(c1)
    inject_upf_congestion(c1)
    step(c1, 14)
    first = decisions(c1)
    assert len(first) == 1
    # operator asks for another run: a new record is appended, the old one is untouched
    r = c1.post("/api/incidents/INC-001/diagnose")
    assert r.status_code == 200 and r.json()["status"] == "simulated"
    after = decisions(c1)
    assert [d["id"] for d in after] == ["AUD-0003", "AUD-0002"]  # AUD-0001 is the provisional one
    assert after[1] == first[0] and after[0]["stage"] == "single"

    c2 = TestClient(create_app(settings))  # a new server process on the same database
    again = decisions(c2)
    assert [d["id"] for d in again] == ["AUD-0003", "AUD-0002"] and again[1] == first[0]
    inc = c2.get("/api/incidents/INC-001").json()
    assert inc["diagnosis"]["recommended_action"] == "scale_capacity"
    assert len(inc["audit"]) >= 5
    # ids keep counting after the restart
    warmed(c2)
    inject(c2, "cpu_overload", "app_2")
    step(c2, 14)
    ids = [d["id"] for d in decisions(c2)]
    assert int(ids[0].removeprefix("AUD-")) > 3


def test_audit_export_contains_decisions_and_events(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 14)
    exp = client.get("/api/audit/export").json()
    assert exp["source_label"] == "Simulation data" and exp["exported_at"].endswith("Z")
    stages = sorted(d["stage"] for d in exp["decisions"])
    assert stages == ["confirmed", "provisional"] and len(exp["events"]) >= 5
    json.dumps(exp)  # serialisable
    assert client.get("/api/audit/export?incident=INC-009").json()["decisions"] == []


def test_audit_endpoints_validate_input(client: TestClient):
    assert client.get("/api/audit/decisions?incident=bogus").status_code == 422
    assert client.get("/api/audit/decisions?decision=maybe").status_code == 422
    assert client.get("/api/audit/events?incident=nope").status_code == 422
    assert client.post("/api/incidents/bogus/diagnose").status_code == 422
    assert client.post("/api/incidents/INC-077/diagnose").status_code == 404


def test_resolved_incident_cannot_be_rediagnosed_and_keeps_its_decision(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 14)
    client.post("/api/sim/clear")
    step(client, 15)
    inc = client.get("/api/incidents/INC-001").json()
    assert inc["status"] == "resolved" and inc["diagnosis"] is not None
    assert client.post("/api/incidents/INC-001/diagnose").status_code == 409
    assert len(decisions(client)) == 1


def test_nothing_real_is_touched_simulated_flag_everywhere(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 14)
    rec = decisions(client)[0]
    assert rec["simulation"]["simulated"] is True
    assert "nothing real" in next(
        e["summary"]
        for e in client.get("/api/audit/events").json()["events"]
        if e["event_type"] == "action_simulated"
    )


def test_second_fault_after_the_first_cleared_is_not_blamed_on_the_first_faults_nodes(
    client: TestClient,
):
    """Regression (found while building the Stage 3 UI test): stale episodes skewed localisation."""
    warmed(client)
    inject_upf_congestion(client)
    step(client, 14)
    client.post("/api/sim/clear")
    step(client, 20)
    assert client.get("/api/incidents/INC-001").json()["status"] == "resolved"
    inject(client, "congestion", "router_1", 0.7)  # the Dashboard panel's default severity
    step(client, 14)
    inc = client.get("/api/incidents/INC-002").json()
    assert inc["localisation"]["ranked"][0]["node_id"] == "router_1"
    assert inc["diagnosis"]["affected_node"] == "router_1" and inc["fault_type"] == "congestion"
    assert inc["status"] == "escalated"
    assert inc["safety_result"]["failed_checks"] == ["Blast radius"]
    assert [d["incident_id"] for d in decisions(client)] == ["INC-002", "INC-001"]
