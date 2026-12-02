"""Stage 2 API: incidents, alerts, node detail, neighbourhood, predictions and WebSocket events."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def step(client: TestClient, n: int = 1) -> None:
    assert client.post("/api/sim/step", json={"steps": n}).status_code == 200


def inject_upf_congestion(client: TestClient) -> None:
    r = client.post(
        "/api/sim/inject",
        json={"fault_type": "congestion", "node_id": "upf_1", "severity": 0.8, "duration_s": 200},
    )
    assert r.status_code == 200


def warmed(client: TestClient) -> TestClient:
    step(client, 45)  # 12-step window plus the quiet baseline
    return client


def test_warming_up_is_reported_honestly(client: TestClient):
    step(client, 3)
    state = client.get("/api/state").json()
    assert state["predictions"] == []
    assert state["engine"]["warming_up"] is True
    assert state["engine"]["mechanism"] == "heuristic_fallback"
    node = client.get("/api/nodes/upf_1").json()
    assert node["prediction"] is None
    assert "Warming up" in node["status_note"]
    assert node["metrics"]["latency_ms"]["quality"] == "measured"  # the data itself is real
    assert client.get("/api/incidents").json() == {"incidents": []}


def test_quiet_network_has_predictions_and_no_incident(client: TestClient):
    warmed(client)
    state = client.get("/api/state").json()
    assert len(state["predictions"]) == 12 and state["engine"]["warming_up"] is False
    assert {p["mechanism"] for p in state["predictions"]} == {"heuristic_fallback"}
    assert max(p["score"] for p in state["predictions"]) < 0.3
    assert client.get("/api/incidents").json()["incidents"] == []
    assert client.get("/api/alerts").json()["alerts"] == []


def test_upf_congestion_raises_alert_and_opens_inc_001(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 8)
    incidents = client.get("/api/incidents").json()["incidents"]
    assert [i["id"] for i in incidents] == ["INC-001"]
    inc = client.get("/api/incidents/INC-001").json()
    assert (
        inc["status"] in ("open", "simulated") and inc["source"] == "simulation"
    )  # Stage 3 diagnoses it
    assert inc["node_id"] == "upf_1"  # detected node
    loc = inc["localisation"]
    assert loc["detected_node"] == "upf_1" and loc["ranked"][0]["node_id"] == "upf_1"
    assert loc["ranked"][0]["evidence"]
    ctx = inc["graph_context"]
    assert {n["node_id"] for n in ctx["neighbours"]} >= {"router_1", "app_1"}
    assert all(a["incident_id"] == "INC-001" for a in inc["alerts"])
    alerts = client.get("/api/alerts").json()["alerts"]
    assert {a["node_id"] for a in alerts} >= {"upf_1"}
    assert alerts[-1]["id"].startswith("ALT-") and all(a["active"] for a in alerts)
    assert {a["mechanism"] for a in alerts} == {"heuristic_fallback"}


def test_node_detail_links_incident_and_neighbours(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 8)
    node = client.get("/api/nodes/upf_1").json()
    assert node["active_incident_id"] == "INC-001" and node["ranked_source_in_incident"] is True
    assert node["prediction"]["score"] > 0.9 and node["risk_class"] == "high"
    assert [i["id"] for i in node["incidents"]] == ["INC-001"]
    assert {n["node_id"] for n in node["neighbours"]} >= {"router_1", "app_1"}
    other = client.get("/api/nodes/upf_3").json()
    assert other["active_incident_id"] is None and other["incidents"] == []
    assert other["prediction"]["score"] < 0.3


def test_neighbourhood_endpoint_returns_paths_and_risk(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 6)
    nb = client.get("/api/topology/neighbourhood", params={"node": "upf_1", "hops": 1}).json()
    assert {n["node_id"] for n in nb["neighbours"]} == {"router_1", "app_1"}
    by = {n["node_id"]: n for n in nb["neighbours"]}
    assert by["app_1"]["relationship"] == "downstream" and by["app_1"]["risk"] > 0.3
    assert by["router_1"]["relationship"] == "upstream"
    assert {tuple(p["nodes"]) for p in nb["paths"]} == {("upf_1", "router_1"), ("upf_1", "app_1")}
    two = client.get("/api/topology/neighbourhood?node=upf_1&hops=2").json()
    assert len(two["neighbours"]) > len(nb["neighbours"])


def test_bad_inputs_are_rejected_with_a_helpful_message(client: TestClient):
    assert client.get("/api/nodes/upf_9").status_code == 404
    assert client.get("/api/nodes/not-a-node").status_code == 422
    assert client.get("/api/incidents/INC-777").status_code == 404
    assert client.get("/api/incidents/xyz").status_code == 422
    assert client.get("/api/topology/neighbourhood?node=nope").status_code == 422
    assert client.get("/api/topology/neighbourhood?node=upf_9").status_code == 404
    assert client.get("/api/topology/neighbourhood?node=upf_1&hops=9").status_code == 422
    assert client.get("/api/alerts?node=bad").status_code == 422


def test_incident_resolves_after_the_fault_clears(client: TestClient):
    warmed(client)
    inject_upf_congestion(client)
    step(client, 6)
    client.post("/api/sim/clear")
    step(client, 25)
    inc = client.get("/api/incidents/INC-001").json()
    assert inc["status"] == "resolved" and inc["closed_at"] is not None
    assert all(not a["active"] for a in inc["alerts"])
    assert client.get("/api/incidents?status=open").json()["incidents"] == []


def test_websocket_streams_predictions_alerts_and_incidents(client: TestClient):
    warmed(client)
    seen: dict[str, dict] = {}
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()  # hello
        inject_upf_congestion(client)
        for _ in range(8):
            step(client)
        for _ in range(200):
            msg = ws.receive_json()
            seen.setdefault(msg["type"] + ":" + str(msg.get("event", "")), msg)
            if "incident:opened" in seen and "alert:raised" in seen:
                break
    assert seen["predictions:"]["scored_nodes"] == 12
    assert seen["alert:raised"]["alert"]["node_id"] == "upf_1"
    assert seen["incident:opened"]["incident"]["id"] == "INC-001"
    assert "frames:" in seen and "event:fault_injected" in seen


def test_preroll_makes_scores_available_at_startup(tmp_path: Path):
    s = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'pre.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=40,
    )
    with TestClient(create_app(s)) as c:
        state = c.get("/api/state").json()
        assert state["engine"]["warming_up"] is False
        assert len(state["predictions"]) == 12
        assert len(state["frames"]) == 12 * 40  # history is simulation data, stored as such
        assert {f["source"] for f in state["frames"]} == {"simulation"}


def test_restart_resolves_stale_incidents_and_continues_numbering(tmp_path: Path):
    s = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'restart.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=0,
    )
    with TestClient(create_app(s)) as c1:
        warmed(c1)
        inject_upf_congestion(c1)
        step(c1, 6)
        assert c1.get("/api/incidents/INC-001").json()["status"] in ("open", "simulated")
    with TestClient(create_app(s)) as c2:
        inc = c2.get("/api/incidents/INC-001").json()
        assert inc["status"] == "resolved" and inc["closed_at"] is not None
        assert all(not a["active"] for a in inc["alerts"])
        warmed(c2)
        inject_upf_congestion(c2)
        step(c2, 6)
        ids = [i["id"] for i in c2.get("/api/incidents").json()["incidents"]]
        assert ids[0] == "INC-002" and "INC-001" in ids
        alert_ids = [a["id"] for a in c2.get("/api/alerts?limit=500").json()["alerts"]]
        assert len(alert_ids) == len(set(alert_ids))
