"""Roadmap section 16.2: one end-to-end test per row of the integration and failure table.

Each test drives the real app through its HTTP API (no mocks of the code under test; only the network
edge is faked where a real network would be needed). Row names are the test names.
"""

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_detect_api import inject_upf_congestion, step, warmed
from tests.test_ml_live import make_client
from tests.test_stage5_llm_provenance import settings_with
from tests.test_stage5_uploads import csv_rows, post, stored
from tests.test_stage6_open5gs import make_adapter, prom_transport, settings_for, source_row, tick


def incident(client: TestClient, inc_id: str = "INC-001") -> dict:
    r = client.get(f"/api/incidents/{inc_id}")
    assert r.status_code == 200, r.text
    return r.json()


def inject(client: TestClient, kind: str, node: str, severity: float = 0.8) -> None:
    r = client.post(
        "/api/sim/inject",
        json={"fault_type": kind, "node_id": node, "severity": severity, "duration_s": 250},
    )
    assert r.status_code == 200


# 1. Normal network: telemetry updates without unjustified fault escalation ------------------------
def test_normal_network_updates_without_unjustified_escalation(client: TestClient):
    warmed(client)
    seen = set()
    for _ in range(20):  # 100 more quiet seconds, checked every tick
        step(client)
        state = client.get("/api/state").json()
        seen.add(max(f["timestamp"] for f in state["frames"]))
        assert client.get("/api/incidents").json()["incidents"] == []
        assert client.get("/api/alerts").json()["alerts"] == []
    assert len(seen) == 20, "telemetry kept updating every tick"
    preds = client.get("/api/state").json()["predictions"]
    assert len(preds) == 12 and max(p["score"] for p in preds) < 0.5
    assert client.get("/api/audit/decisions").json()["decisions"] == []


# 2. UPF congestion: alert, topology context, diagnosis and safety evaluation ----------------------
def test_upf_congestion_gives_alert_topology_diagnosis_and_safety(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 14)
    alerts = client.get("/api/alerts").json()["alerts"]
    assert any(a["node_id"] == "upf_1" for a in alerts)
    inc = incident(client)
    assert inc["localisation"]["ranked"][0]["node_id"] == "upf_1"
    hood = client.get("/api/topology/neighbourhood", params={"node": "upf_1"}).json()
    assert hood["node_id"] == "upf_1" and len(hood["neighbours"]) >= 2
    assert inc["diagnosis"]["fault_type"] == "congestion"
    assert len(inc["safety_result"]["checks"]) == 6
    assert inc["safety_result"]["decision"] == "permitted"
    assert inc["simulation"] is not None and inc["simulation"]["simulated"] is True


# 3. CPU overload: appropriate fault evidence and candidate action ---------------------------------
def test_cpu_overload_has_cpu_evidence_and_a_valid_candidate_action(client: TestClient):
    warmed(client)
    inject(client, "cpu_overload", "app_1", 0.9)
    step(client, 14)
    d = incident(client)["diagnosis"]
    assert d["fault_type"] == "cpu_overload" and d["affected_node"] == "app_1"
    assert any(e.startswith("CPU ") and e.endswith("|Telemetry") for e in d["supporting_evidence"])
    assert d["recommended_action"] in {"scale_capacity", "migrate_workload"}
    assert d["provider_label"] == "Offline rules"


# 4. Missing model checkpoint: explicit heuristic fallback -----------------------------------------
def test_missing_model_checkpoint_gives_explicit_heuristic_fallback(tmp_path: Path):
    with make_client(tmp_path, model_dir=tmp_path / "absent") as c:
        model = c.get("/api/model").json()
        assert model["loaded"] is False and model["mechanism"] == "heuristic_fallback"
        step(c, 45)
        inject_upf_congestion(c)
        step(c, 14)
        inc = incident(c)
        assert inc["prediction"]["mechanism"] == "heuristic_fallback"
        assert inc["diagnosis"] is not None and inc["safety_result"] is not None  # still complete
        rec = c.get("/api/audit/decisions").json()["decisions"][0]
        assert rec["mechanism"] == "heuristic_fallback"


# 5. LLM unavailable: controlled diagnostic fallback -----------------------------------------------
def test_llm_unavailable_falls_back_to_offline_diagnosis_with_review(tmp_path: Path):
    app = create_app(settings_with(tmp_path, anthropic_api_key="sk-test-not-real"))
    with TestClient(app) as c:
        rt = app.state.runtime

        def down(*_):
            raise httpx.ConnectError("network unreachable")

        rt.llm._post = down
        assert c.post("/api/llm/select", json={"provider": "anthropic"}).status_code == 200
        warmed(c)
        inject_upf_congestion(c)
        step(c, 14)
        rt.wait_for_diagnoses(30)
        d = incident(c)["diagnosis"]
        assert d["provider"] == "offline" and d["provider_label"] == "Offline rules"
        assert d["requires_human_review"] is True and d["validation_passed"] is False
        assert any(n.startswith("fail:") for n in d["validation_notes"])
        assert d["recommended_action"] == "scale_capacity"  # still a catalogue action
        assert "sk-test-not-real" not in json.dumps(d)


# 6. Missing calibration labels: no invalid adaptive calibration update ----------------------------
def test_missing_calibration_labels_never_update_calibration(tmp_path: Path):
    with make_client(tmp_path) as c:
        cal = c.app.state.runtime.model_status.calibration
        q_before = c.get("/api/model").json()["calibration"]["q"]
        assert cal.refresh(None, None) is False
        assert cal.refresh([0.9, 0.1], [None, None]) is False  # labels present but all missing
        info = c.get("/api/model").json()["calibration"]
        assert info["q"] == q_before, "the last valid calibration is kept, not replaced"
        assert info["status"] == "stale" and "keeping the last valid calibration" in info["note"]
        step(c, 45)
        assert all(p["interval"] is not None for p in c.get("/api/state").json()["predictions"])


# 7. Unsafe action: rejection with a specific constraint reason ------------------------------------
def test_unsafe_action_is_rejected_with_the_specific_constraint(client: TestClient):
    warmed(client)
    inject(client, "congestion", "router_1", 0.9)
    step(client, 14)
    inc = incident(client)
    assert inc["status"] == "escalated" and inc["simulation"] is None
    assert inc["safety_result"]["failed_checks"] == ["Blast radius"]
    assert inc["safety_result"]["summary"].startswith("Blast radius 9 exceeds 4")
    rec = client.get("/api/audit/decisions", params={"incident": "INC-001"}).json()["decisions"][0]
    assert rec["decision"] == "escalated" and rec["simulation"] is None


# 8. Open5GS disconnected: visible source failure and controlled fallback ---------------------------
def test_open5gs_disconnected_is_visible_and_fallback_is_a_labelled_choice(tmp_path: Path):
    client = TestClient(
        create_app(settings_for(tmp_path, "open5gs_live", prometheus_url="http://127.0.0.1:9"))
    )
    client.app.state.runtime.adapter = make_adapter(prom_transport(None, down=True))
    tick(client, 3)
    row = source_row(client, "open5gs_live")
    assert row["health"] == "down" and row["label"] == "Open5GS live: disconnected"
    assert row["offer_fallback"] is True
    assert client.get("/api/telemetry").json()["frames"] == [], "no synthetic frames stored"
    res = client.post("/api/sources/switch", json={"source": "simulation", "fallback": True})
    assert res.status_code == 200
    sim = next(s for s in res.json() if s["source"] == "simulation")
    assert sim["active"] and sim["fallback_active"] and "not live 5G telemetry" in sim["detail"]


# 9. Invalid uploaded data: validation error without corrupting storage ----------------------------
def test_invalid_upload_is_rejected_and_storage_is_untouched(client: TestClient):
    step(client, 5)
    live_before = len(client.get("/api/telemetry").json()["frames"])
    good_rows = csv_rows(10).splitlines()
    bad = "\n".join([*good_rows, "not-a-time,upf_1,abc,0.4,20,0.01,400,"]) + "\n"
    r = post(client, "telemetry", "mixed.csv", bad)
    assert r.status_code == 422
    out = r.json()
    assert out["accepted"] is False and out["stored_nothing"] is True and out["errors"]
    assert stored(client) == (0, 0), "even the ten good rows were not stored"
    assert len(client.get("/api/telemetry").json()["frames"]) == live_before
    assert client.get("/api/health").status_code == 200
    # a valid file still works afterwards
    assert post(client, "telemetry", "ok.csv", csv_rows(10)).status_code == 200
    assert stored(client) == (10, 1)


# 10. Browser reconnect: recent state recovered correctly ------------------------------------------
def test_browser_reconnect_recovers_frames_and_incident_state(client: TestClient):
    warmed(client)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        inject_upf_congestion(client)
        step(client, 2)
        last = None
        for _ in range(2):
            msg = ws.receive_json()
            while msg["type"] != "frames":
                msg = ws.receive_json()
            last = msg
    step(client, 12)  # the browser was away for 12 ticks, an incident opened and was diagnosed
    with client.websocket_connect("/ws") as ws2:
        hello = ws2.receive_json()
        assert hello["type"] == "hello"
        caught_up = client.get("/api/state", params={"since": last["timestamp"]}).json()
        stamps = sorted({f["timestamp"] for f in caught_up["frames"]})
        assert len(stamps) == 12 and stamps[0] > last["timestamp"]
        assert len(set(stamps)) == len(stamps), "no duplicates"
        inc = incident(client)
        assert inc["diagnosis"] is not None and inc["status"] == "simulated"
        step(client)
        assert ws2.receive_json() is not None  # live stream resumes
