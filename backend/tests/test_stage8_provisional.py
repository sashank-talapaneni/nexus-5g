"""Stage 8 (T95): an early provisional diagnosis with no action, then a recorded re-check."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.bench import diagnosis as bench
from app.config_loader import load_scoring, load_topology
from app.diagnosis.kb import KnowledgeBase
from app.diagnosis.providers import provisional_ready
from app.main import create_app
from app.schemas.enums import FaultType
from tests.stage8_context import context_with_z
from tests.test_detect_api import inject_upf_congestion, step, warmed


@pytest.mark.parametrize(
    ("z", "ready"),
    [
        ({"latency_ms": 12.0}, True),  # a clean latency spike
        ({"latency_ms": 12.0, "prb_utilization": 1.0}, False),  # PRB still moving: maybe congestion
        ({"latency_ms": 12.0, "packet_loss": 13.0, "prb_utilization": 0.2}, True),  # loss rule
        ({"latency_ms": 12.0, "packet_loss": 4.0}, False),  # loss that a latency spike never causes
        ({"latency_ms": 12.0, "memory": 2.0}, False),
        ({"packet_loss": 9.0, "latency_ms": 2.0}, True),
        ({"packet_loss": 9.0, "latency_ms": 2.0, "prb_utilization": 1.5}, False),
        ({"cpu": 7.0}, True),
        ({"cpu": 7.0, "prb_utilization": 2.0}, False),
        ({"prb_utilization": 5.0, "latency_ms": 12.0}, True),
        ({"latency_ms": 1.0}, False),  # no rule matches: never provisional
    ],
)
def test_early_signature_is_held_while_it_could_still_be_another_fault(z, ready):
    assert provisional_ready(context_with_z(z)) is ready


def decisions(client):
    rows = client.get("/api/audit/decisions", params={"incident": "INC-001"}).json()["decisions"]
    return sorted(rows, key=lambda r: r["id"])


def test_provisional_record_takes_no_action_and_the_recheck_confirms_it(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    first = None
    for _ in range(14):
        step(client, 1)
        rows = decisions(client)
        if rows and first is None:
            first = rows
            inc = client.get("/api/incidents/INC-001").json()
            assert inc["status"] == "open" and inc["diagnosis"] is None
            assert inc["simulation"] is None and inc["safety_result"] is None
    assert [r["stage"] for r in first] == ["provisional"]
    assert first[0]["simulation"] is None
    assert first[0]["reason"].startswith("Provisional: no action until the re-check")

    early, final = decisions(client)
    assert early == first[0]  # append-only: the first record is never edited
    assert final["stage"] == "confirmed" and final["amends"] == early["id"]
    assert final["changes"] == "unchanged" and final["simulation"]["simulated"] is True
    events = client.get("/api/audit/events?incident=INC-001").json()["events"]
    assert sum(e["event_type"] == "incident_opened" for e in events) == 1
    stages = [e["details"].get("stage") for e in events if e["event_type"] == "diagnosis_created"]
    assert sorted(stages) == ["confirmed", "provisional"]


def test_provisional_can_be_turned_off(settings):
    settings.provisional_after_s = -1
    with TestClient(create_app(settings)) as client:
        warmed(client)
        inject_upf_congestion(client)
        step(client, 14)
        assert [r["stage"] for r in decisions(client)] == ["single"]


def test_a_changed_diagnosis_is_written_as_an_amendment(monkeypatch):
    """Force a wrong early answer: the re-check must say exactly what changed."""
    from app.diagnosis import orchestrator as module

    real = module.resolve_diagnosis
    calls = []

    def first_answer_wrong(ctx, provider, offline):
        d = real(ctx, provider, offline)
        calls.append(d)
        if len(calls) > 1:
            return d
        return d.model_copy(update={"fault_type": FaultType.LATENCY_SPIKE})

    monkeypatch.setattr(module, "resolve_diagnosis", first_answer_wrong)
    topo, scoring = load_topology(), load_scoring()
    case = bench.make_cases([n.id for n in topo.nodes])[0]
    row = bench.run_case(replace(case), topo, scoring, KnowledgeBase())
    assert row["provisional"]["amended"] is True and row["cause"] is True


def test_benchmark_reports_the_first_record_and_the_decision_separately():
    out = bench.run()
    assert out["injection_to_first_record_p95_s"] <= out["injection_to_audit_p95_s"]
    p = out["provisional"]
    assert 0 < p["n"] <= out["n"] and p["congestion_correct"] == p["congestion_n"]
