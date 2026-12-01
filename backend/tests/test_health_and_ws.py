from fastapi.testclient import TestClient

from app.settings import Settings


def test_health_ok(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["data_source"] == "simulation"
    assert body["llm_provider"] == "offline"


def test_ws_stub_greets(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"


def test_cors_allows_only_local_frontend(client: TestClient) -> None:
    ok = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_settings_defaults_bind_localhost_and_hide_keys() -> None:
    s = Settings(_env_file=None, anthropic_api_key="secret-value")
    assert s.host == "127.0.0.1"
    assert s.data_source == "simulation"
    assert "secret-value" not in repr(s)
