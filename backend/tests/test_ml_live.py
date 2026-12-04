"""Stage 4 integration: GRU in the live pipeline, fallback labelling, explanation and forecast API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def make_client(tmp_path: Path, **kw) -> TestClient:
    s = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 't.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=0,
        **kw,
    )
    return TestClient(create_app(s))


def step(c: TestClient, n: int) -> None:
    assert c.post("/api/sim/step", json={"steps": n}).status_code == 200


def inject(c: TestClient) -> None:
    r = c.post(
        "/api/sim/inject",
        json={"fault_type": "congestion", "node_id": "upf_1", "severity": 0.8, "duration_s": 300},
    )
    assert r.status_code == 200


@pytest.fixture(scope="module")
def faulted(tmp_path_factory):
    c = make_client(tmp_path_factory.mktemp("gru"))
    with c:
        step(c, 45)
        inject(c)
        step(c, 12)
        yield c


def test_labelled_fault_scores_with_temporal_gru_interval_and_alert(faulted):
    state = faulted.get("/api/state").json()
    assert state["engine"]["mechanism"] == "temporal_gru"
    preds = {p["node_id"]: p for p in state["predictions"]}
    p = preds["upf_1"]
    assert p["mechanism"] == "temporal_gru" and p["model_id"].startswith("gru_v2-")
    assert p["score"] > 0.9
    assert p["calibration_status"] == "calibrated"
    assert 0 <= p["interval"]["lower"] <= p["score"] <= p["interval"]["upper"] <= 1
    assert p["interval"]["target_coverage"] == pytest.approx(0.9)
    alerts = faulted.get("/api/alerts").json()["alerts"]
    assert any(a["node_id"] == "upf_1" and a["active"] for a in alerts)
    inc = faulted.get("/api/incidents").json()["incidents"][0]
    assert inc["prediction"]["mechanism"] == "temporal_gru"


def test_quiet_nodes_stay_low_under_the_gru(tmp_path):
    c = make_client(tmp_path)
    with c:
        step(c, 45)
        preds = c.get("/api/state").json()["predictions"]
        assert len(preds) == 12 and {p["mechanism"] for p in preds} == {"temporal_gru"}
        assert max(p["score"] for p in preds) < 0.3
        assert c.get("/api/incidents").json()["incidents"] == []


def test_model_endpoint_reports_identity_and_calibration(faulted):
    m = faulted.get("/api/model").json()
    assert m["loaded"] is True and m["mechanism"] == "temporal_gru"
    assert len(m["checkpoint_sha256"]) == 64 and m["window_length"] == 12
    assert "no graph message passing" in m["architecture"]
    cal = m["calibration"]
    assert cal["status"] == "calibrated" and cal["meets_min_windows"] is True
    # the measured value is served as it is; whether it meets the pass mark is tested in
    # test_ml_core (currently a recorded miss, T96)
    assert 0 < cal["measured_coverage"] <= 1 and cal["target_coverage"] == pytest.approx(0.9)
    assert m["fallback_reason"] is None


def test_explanation_has_every_required_part(faulted):
    inc_id = faulted.get("/api/incidents").json()["incidents"][0]["id"]
    e = faulted.get(f"/api/incidents/{inc_id}/explanation").json()
    assert e["live"] is True and e["node_id"] == "upf_1"
    assert e["mechanism"] == "temporal_gru" and e["interval"] and e["calibration_status"]
    assert e["abnormal_metrics"] and e["metric_changes"] and e["drivers"]
    row = next(r for r in e["metric_changes"] if r["abnormal"])
    assert {"baseline", "current", "change_pct", "linked_evidence"} <= set(row)
    assert e["relevant_edges"] and all(
        "plausible relationship" in x["note"] for x in e["relevant_edges"]
    )
    assert "not the GRU" in e["aux_model"]["label"] and e["aux_model"]["top_features"]
    assert (
        len(e["attention"]["steps"]) == 12 and "not an explanation" in e["attention"]["disclaimer"]
    )
    assert e["evidence_source"] == "Simulation data" and any("never live" in s for s in e["limits"])
    assert faulted.get("/api/incidents/INC-999/explanation").status_code == 404


def test_metric_graph_endpoint(faulted):
    g = faulted.get("/api/metric-graph").json()
    assert g["edges"] and "not causal proof" in g["note"]
    assert all(e["slice_votes"] >= 2 and e["slices_total"] == 3 for e in g["edges"])


def test_forecast_endpoint_uses_stored_timestamps(faulted):
    f = faulted.get("/api/forecast/upf_1").json()
    assert f["available"] is True and f["label"] == "Estimate"
    assert {p["horizon_s"] for p in f["points"]} == {60, 180, 300}
    assert f["sample_interval_s"] == pytest.approx(5.0) and f["sla_slice"] == "eMBB"
    assert faulted.get("/api/forecast/app_9").status_code == 404


def test_missing_model_checkpoint_falls_back_and_says_so(tmp_path):
    c = make_client(tmp_path, model_dir=tmp_path / "no_such_model")
    with c:
        m = c.get("/api/model").json()
        assert m["loaded"] is False and m["mechanism"] == "heuristic_fallback"
        assert "missing model file" in m["fallback_reason"]
        assert m["calibration"]["status"] == "unavailable"
        step(c, 45)
        inject(c)
        step(c, 12)
        state = c.get("/api/state").json()
        assert state["engine"]["mechanism"] == "heuristic_fallback"
        preds = state["predictions"]
        assert {p["mechanism"] for p in preds} == {"heuristic_fallback"}
        assert all(
            p["interval"] is None and p["calibration_status"] == "unavailable" for p in preds
        )
        assert any(p["node_id"] == "upf_1" and p["score"] > 0.6 for p in preds)  # still detects
        inc_id = c.get("/api/incidents").json()["incidents"][0]["id"]
        e = c.get(f"/api/incidents/{inc_id}/explanation").json()
        assert e["mechanism"] == "heuristic_fallback" and e["aux_model"] is None
        assert any("heuristic fallback" in s for s in e["limits"])


def test_heuristic_setting_is_labelled_not_hidden(tmp_path):
    c = make_client(tmp_path, scorer="heuristic")
    with c:
        m = c.get("/api/model").json()
        assert m["loaded"] is False and "configuration" in m["fallback_reason"]


def test_calibration_labels_missing_in_live_use_keeps_last_and_flags(tmp_path):
    c = make_client(tmp_path)
    with c:
        rt = c.app.state.runtime
        state = rt.model_status.calibration
        assert state.refresh(None, None) is False
        step(c, 45)
        preds = c.get("/api/state").json()["predictions"]
        assert {p["calibration_status"] for p in preds} == {"stale"}
        assert all(p["interval"] is not None for p in preds)  # last valid calibration still used
        cal = c.get("/api/model").json()["calibration"]
        assert cal["status"] == "stale" and "No labels" in cal["note"]
