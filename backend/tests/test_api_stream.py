import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def step(client: TestClient, n: int = 1) -> dict:
    r = client.post("/api/sim/step", json={"steps": n})
    assert r.status_code == 200, r.text
    return r.json()


def test_state_is_empty_before_any_frames(client: TestClient) -> None:
    body = client.get("/api/state").json()
    assert body["frames"] == [] and body["seq"] == 0 and body["latest_timestamp"] is None
    assert body["source"] == "simulation" and body["source_label"] == "Simulation data"
    assert body["fallback_active"] is False and body["sim"]["seed"] == 42


def test_state_returns_recent_frames_and_since_returns_only_newer(client: TestClient) -> None:
    step(client, 5)
    full = client.get("/api/state").json()
    assert len(full["frames"]) == 5 * 12 and full["seq"] == 5
    mark = full["frames"][2 * 12]["timestamp"]  # third tick
    newer = client.get("/api/state", params={"since": mark}).json()
    assert len(newer["frames"]) == 2 * 12
    assert all(f["timestamp"] > mark for f in newer["frames"])
    assert client.get("/api/state", params={"since": "2026-01-01T00:00:00"}).status_code == 422


def test_telemetry_filters(client: TestClient) -> None:
    step(client, 4)
    r = client.get("/api/telemetry", params={"node": "upf_1"}).json()
    assert len(r["frames"]) == 4 and not r["truncated"]
    assert {f["node_id"] for f in r["frames"]} == {"upf_1"}
    assert len(client.get("/api/telemetry", params={"slice": "mMTC"}).json()["frames"]) == 16
    ts = r["frames"][1]["timestamp"]
    assert (
        len(client.get("/api/telemetry", params={"node": "upf_1", "since": ts}).json()["frames"])
        == 2
    )
    assert (
        len(client.get("/api/telemetry", params={"node": "upf_1", "until": ts}).json()["frames"])
        == 2
    )
    small = client.get("/api/telemetry", params={"limit": 7}).json()
    assert len(small["frames"]) == 7 and small["truncated"]
    assert client.get("/api/telemetry", params={"node": "bogus"}).status_code == 422
    assert client.get("/api/telemetry", params={"limit": 0}).status_code == 422


def test_topology_endpoint(client: TestClient) -> None:
    t = client.get("/api/topology").json()
    assert len(t["nodes"]) == 12 and t["slices"] == ["eMBB", "URLLC", "mMTC"]


def test_inject_changes_telemetry_and_records_ground_truth(client: TestClient) -> None:
    step(client, 3)
    r = client.post(
        "/api/sim/inject",
        json={"fault_type": "congestion", "node_id": "upf_1", "severity": 0.9, "duration_s": 120},
    )
    assert r.status_code == 200
    gt = r.json()["ground_truth"]
    assert (
        gt["id"] == 1
        and gt["node_id"] == "upf_1"
        and gt["scenario_id"] == "SCN-manual_congestion-42"
    )
    step(client, 8)
    frames = client.get("/api/telemetry", params={"node": "upf_1", "limit": 500}).json()["frames"]
    lat = [f["metrics"]["latency_ms"]["value"] for f in frames]
    assert max(lat[3:]) > 2.5 * max(lat[:3])
    assert frames[-1]["fault_label"] is True and frames[-1]["fault_type"] == "congestion"
    st = client.get("/api/state").json()
    assert [a["node_id"] for a in st["active_faults"]] == ["upf_1"]


def test_clear_removes_faults(client: TestClient) -> None:
    client.post("/api/sim/inject", json={"fault_type": "cpu_overload", "node_id": "app_2"})
    step(client, 4)
    assert client.post("/api/sim/clear").json() == {"cleared": 1}
    step(client, 2)
    assert client.get("/api/state").json()["active_faults"] == []
    last = client.get("/api/telemetry", params={"node": "app_2", "limit": 1}).json()["frames"][0]
    assert last["fault_label"] is False
    assert client.post("/api/sim/clear").json() == {"cleared": 0}


@pytest.mark.parametrize(
    "body",
    [
        {"fault_type": "meteor", "node_id": "upf_1"},
        {"fault_type": "congestion", "node_id": "upf_1", "severity": 5},
        {"fault_type": "congestion", "node_id": "upf_9"},
        {"fault_type": "congestion", "node_id": "upf_1", "duration_s": 1},
        {"fault_type": "congestion"},
    ],
)
def test_inject_validates_input(client: TestClient, body: dict) -> None:
    assert client.post("/api/sim/inject", json=body).status_code == 422


def test_sources_status_is_honest(client: TestClient) -> None:
    before = {s["source"]: s for s in client.get("/api/sources/status").json()}
    assert before["simulation"]["active"] and before["simulation"]["health"] == "degraded"
    assert before["open5gs_live"]["health"] == "not_configured"
    step(client)
    after = {s["source"]: s for s in client.get("/api/sources/status").json()}
    assert after["simulation"]["health"] == "ok" and after["simulation"]["last_frame_at"]
    assert all(s["fallback_active"] is False for s in after.values())


def test_non_simulation_source_refuses_injection(tmp_path: Path) -> None:
    s = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'u.sqlite').as_posix()}",
        data_source="upload",
        collector_enabled=False,
    )
    c = TestClient(create_app(s))
    assert (
        c.post("/api/sim/inject", json={"fault_type": "congestion", "node_id": "upf_1"}).status_code
        == 409
    )
    assert c.post("/api/sim/clear").status_code == 409
    assert c.post("/api/sim/step").status_code == 409
    assert c.get("/api/state").json()["sim"] is None


# ---- WebSocket --------------------------------------------------------------------------
def recv(ws, skip=("predictions",)):
    """Next message, ignoring the per-tick predictions message (Stage 2)."""
    while True:
        msg = ws.receive_json()
        if msg.get("type") not in skip:
            return msg


def test_ws_hello_then_frames_and_events_are_broadcast(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["source"] == "simulation"
        step(client)
        msg = recv(ws)
        assert msg["type"] == "frames" and msg["seq"] == 1 and len(msg["frames"]) == 12
        client.post("/api/sim/inject", json={"fault_type": "latency_spike", "node_id": "router_1"})
        ev = recv(ws)
        assert ev["type"] == "event" and ev["event"] == "fault_injected"
        assert ev["ground_truth"]["node_id"] == "router_1"
        client.post("/api/sim/clear")
        assert recv(ws)["event"] == "faults_cleared"
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}


def test_ws_broadcasts_to_every_client(client: TestClient) -> None:
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        a.receive_json(), b.receive_json()
        step(client)
        assert recv(a)["seq"] == recv(b)["seq"] == 1


def test_reconnect_recovers_missed_frames_over_http(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        step(client, 2)
        last = [recv(ws) for _ in range(2)][-1]
    # client is now disconnected; the stream keeps going
    step(client, 3)
    with client.websocket_connect("/ws") as ws2:
        hello = ws2.receive_json()
        assert hello["seq"] == 5  # tells the client it missed ticks
        caught_up = client.get("/api/state", params={"since": last["timestamp"]}).json()
        stamps = sorted({f["timestamp"] for f in caught_up["frames"]})
        assert len(stamps) == 3 and stamps[0] > last["timestamp"]
        step(client)
        assert ws2.receive_json()["seq"] == 6  # live stream resumes


def test_dead_client_does_not_break_broadcast(client: TestClient) -> None:
    rt = client.app.state.runtime

    class Dead:
        async def send_json(self, _):
            raise RuntimeError("gone")

    rt.hub.add(Dead())
    step(client)
    assert len(rt.hub.clients) == 0


def test_collector_runs_fast_with_speed_multiplier_and_stops(tmp_path: Path) -> None:
    s = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'c.sqlite').as_posix()}",
        collector_enabled=True,
        collector_speed=1000.0,  # 5 s of simulated time per 5 ms of real time
    )
    app = create_app(s)
    with TestClient(app) as c:
        # poll until a few ticks exist; never sleeps for real simulated seconds
        for _ in range(100):
            if c.get("/api/state").json()["seq"] >= 4:
                break
            asyncio.run(asyncio.sleep(0.02))
        body = c.get("/api/state").json()
        assert body["seq"] >= 4 and body["sim"]["running"] is True
    assert app.state.runtime.collector.running is False
