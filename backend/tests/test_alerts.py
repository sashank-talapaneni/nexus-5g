import re
from datetime import timedelta

import pytest

from app.detect.alerts import (
    TRANSITIONS,
    AlertEngine,
    IncidentError,
    IncidentManager,
    risk_class,
)
from app.schemas.common import INCIDENT_ID_RE, NODE_ID_RE
from app.schemas.enums import AlertSeverity, DataSource, IncidentStatus, RiskClass
from tests.helpers import GRAPH, SCORING, T0, inject, pred, run_ticks, warm

CFG = SCORING.alerts


def engine(start_id: int = 1) -> AlertEngine:
    return AlertEngine(CFG, DataSource.SIMULATION, start_id)


def feed(eng: AlertEngine, node: str, scores: list[float]):
    events = []
    for t, s in enumerate(scores):
        events.append([e.kind for e in eng.process({node: pred(node, s, t)})])
    return events


def test_needs_consecutive_ticks_to_raise():
    ev = feed(engine(), "upf_1", [0.5, 0.1, 0.5, 0.5])
    assert ev == [[], [], [], ["raised"]]  # the lone spike resets the counter


def test_very_high_score_raises_immediately():
    ev = feed(engine(), "upf_1", [CFG.immediate_score + 0.05])
    assert ev == [["raised"]]


def test_hysteresis_band_keeps_alert_and_clear_needs_consecutive_ticks():
    mid = (CFG.clear_score + CFG.warning_score) / 2  # inside the band: neither raises nor clears
    low = CFG.clear_score - 0.1
    eng = engine()
    ev = feed(eng, "upf_1", [0.5, 0.5, mid, mid, low, mid, low, low])
    assert ev[1] == ["raised"]
    assert ev[2] == [] and ev[3] == []  # still active inside the band
    assert ev[4] == [] and ev[5] == []  # one low tick then back up: counter resets
    assert ev[6] == []
    assert ev[7] == ["cleared"]
    assert eng.active_alert("upf_1") is None


def test_one_active_alert_per_node_and_upgrade_in_place():
    eng = engine()
    warn = (CFG.warning_score + CFG.fault_score) / 2
    feed(eng, "upf_1", [warn, warn])
    first = eng.active_alert("upf_1")
    assert first is not None and first.severity == AlertSeverity.WARNING
    ev = feed(eng, "upf_1", [0.65, 0.65, 0.65])
    assert ev[0] == ["upgraded"] and ev[1] == [] and ev[2] == []  # de-duplicated
    again = eng.active_alert("upf_1")
    assert again is first and again.severity == AlertSeverity.FAULT
    assert len(eng.active_alerts()) == 1


def test_alert_ids_are_sequential_and_nodes_independent():
    eng = engine(start_id=7)
    eng.process({"upf_1": pred("upf_1", 0.8), "app_1": pred("app_1", 0.8)})
    eng.process({"upf_1": pred("upf_1", 0.8, 1), "app_1": pred("app_1", 0.8, 1)})
    ids = sorted(a.id for a in eng.active_alerts())
    assert ids == ["ALT-00007", "ALT-00008"]
    assert all(re.fullmatch(r"ALT-\d{5}", i) for i in ids)


def manager() -> IncidentManager:
    return IncidentManager(CFG, GRAPH, DataSource.SIMULATION)


def raise_alert(eng: AlertEngine, mgr: IncidentManager, node: str, t: int = 0):
    events = eng.process({node: pred(node, 0.95, t)})
    return [mgr.on_alert(e, pred(node, 0.95, t), None) for e in events]


def test_incident_ids_sequential_and_consistent():
    eng, mgr = engine(), manager()
    (e1,) = raise_alert(eng, mgr, "upf_1")
    (e2,) = raise_alert(eng, mgr, "app_3")  # four hops from upf_1: a separate incident
    assert (e1.kind, e1.incident.id) == ("opened", "INC-001")
    assert (e2.kind, e2.incident.id) == ("opened", "INC-002")
    for inc in mgr.incidents.values():
        assert INCIDENT_ID_RE.match(inc.id) and NODE_ID_RE.match(inc.node_id)
        assert all(a.incident_id == inc.id for a in inc.alerts)
        assert inc.status == IncidentStatus.OPEN and inc.source == DataSource.SIMULATION


def test_nearby_alert_joins_the_open_incident():
    eng, mgr = engine(), manager()
    raise_alert(eng, mgr, "upf_1")
    (ev,) = raise_alert(eng, mgr, "router_1", 1)  # one hop away
    assert ev.kind == "updated" and ev.incident.id == "INC-001"
    assert [a.node_id for a in ev.incident.alerts] == ["upf_1", "router_1"]
    assert len(mgr.incidents) == 1


def test_incident_resolves_when_all_alerts_clear():
    eng, mgr = engine(), manager()
    raise_alert(eng, mgr, "upf_1")
    inc = mgr.incidents["INC-001"]
    for t in range(1, CFG.clear_ticks + 1):
        for e in eng.process({"upf_1": pred("upf_1", 0.0, t)}):
            result = mgr.on_alert(e, None, None)
    assert result.kind == "resolved"
    assert inc.status == IncidentStatus.RESOLVED
    assert inc.closed_at == T0 + timedelta(seconds=5 * CFG.clear_ticks)
    assert not inc.alerts[0].active and inc.alerts[0].cleared_at is not None
    # the same node alerting again opens a new incident
    (ev,) = raise_alert(eng, mgr, "upf_1", 10)
    assert ev.kind == "opened" and ev.incident.id == "INC-002"


def test_lifecycle_transitions():
    eng, mgr = engine(), manager()
    raise_alert(eng, mgr, "upf_1")
    inc = mgr.incidents["INC-001"]
    mgr.transition(inc, IncidentStatus.DIAGNOSING, T0)
    mgr.transition(inc, IncidentStatus.ESCALATED, T0)
    assert inc.status == IncidentStatus.ESCALATED
    with pytest.raises(IncidentError):
        mgr.transition(inc, IncidentStatus.OPEN, T0)  # no way back
    mgr.transition(inc, IncidentStatus.RESOLVED, T0 + timedelta(seconds=30))
    assert inc.closed_at == T0 + timedelta(seconds=30)
    assert TRANSITIONS[IncidentStatus.CLOSED] == set()
    with pytest.raises(IncidentError):
        mgr.transition(inc, IncidentStatus.DIAGNOSING, T0)


def test_stale_incidents_are_resolved():
    eng, mgr = engine(), manager()
    raise_alert(eng, mgr, "upf_1")
    out = mgr.resolve_stale(T0 + timedelta(minutes=1))
    assert [i.status for i in out] == [IncidentStatus.RESOLVED]
    assert mgr.live() == []


def test_risk_classes():
    assert risk_class(None, CFG) is None
    assert risk_class(CFG.risk_high, CFG) == RiskClass.HIGH
    assert risk_class(CFG.risk_medium, CFG) == RiskClass.MEDIUM
    assert risk_class(0.0, CFG) == RiskClass.LOW


def test_engine_end_to_end_ids_and_single_incident():
    sim, eng = warm(ticks=40)
    inject(sim, "congestion", "upf_1", 0.8, ticks=30)
    results = run_ticks(sim, eng, 50)
    opened = [e for r in results for e in r.incident_events if e.kind == "opened"]
    assert [e.incident.id for e in opened] == ["INC-001"]  # neighbours join, no INC-002
    inc = eng.incidents.incidents["INC-001"]
    assert inc.status == IncidentStatus.RESOLVED
    alert_nodes = {a.node_id for a in inc.alerts}
    assert "upf_1" in alert_nodes
    assert all(a.incident_id == "INC-001" for a in inc.alerts)
    assert all(not a.active for a in inc.alerts)
    assert inc.risk == RiskClass.HIGH
