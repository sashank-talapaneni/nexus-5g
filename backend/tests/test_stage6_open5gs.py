"""Stage 6: Prometheus mapping, quality flags, recorded replay, capture, fallback and labels."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ingest.open5gs import (
    FORMAT_VERSION,
    METRIC_MAP,
    NODES,
    QUERIES,
    PrometheusAdapter,
    PrometheusClient,
    RecordedSessionAdapter,
    SourceUnavailable,
    capture_session,
    map_responses,
    read_session,
    scalar,
    vector,
    write_placeholder_session,
)
from app.main import create_app
from app.schemas.enums import DataSource
from app.settings import Settings

T0 = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)
KPIS = {
    "cpu": 0.30,
    "memory": 0.06,
    "latency_ms": 4.5,
    "packet_loss": 0.004,
    "throughput_mbps": 41.5,
    "prb_utilization": 0.31,
}
CONTEXT = {"amf_registered_ues": 3, "smf_pdu_sessions": 3, "upf_sessions": 3, "targets_up": 8}
GOOD = {**{k: {n: v for n in NODES} for k, v in KPIS.items()}, **CONTEXT}


def responses(upf: dict | None = None, **over) -> dict:
    """Prometheus answers for one sample; `upf` replaces single KPI values of upf_1 only."""
    vals = {**GOOD, **over}
    for name, value in (upf or {}).items():
        series = {**vals[name]}
        if value is None:
            del series["upf_1"]
        else:
            series["upf_1"] = value
        vals[name] = series
    return {q: vector(v, 1.0) for q, v in vals.items()}


def by_node(frames: list[dict]) -> dict[str, dict]:
    return {f["node_id"]: f for f in frames}


# ---- mapping --------------------------------------------------------------------------------
def test_scalar_reads_prometheus_shapes():
    assert scalar(vector(0.5, 1)) == 0.5
    assert scalar(vector(None, 1)) is None  # empty result
    assert scalar({"status": "error"}) is None
    assert scalar({"status": "success", "data": {"result": [{"value": [1, "NaN"]}]}}) is None
    assert scalar({"status": "success", "data": {"result": [{"value": [1, "abc"]}]}}) is None
    assert scalar("garbage") is None


def test_mapping_gives_canonical_units_and_quality_flags():
    frames = by_node(map_responses(T0, responses(), DataSource.OPEN5GS_LIVE))
    assert set(frames) == set(NODES) and len(frames) == 12  # every node of the topology
    upf = frames["upf_1"]["metrics"]
    assert upf["throughput_mbps"] == {"value": 41.5, "quality": "derived"}
    assert upf["packet_loss"] == {"value": 0.004, "quality": "derived"}
    assert upf["latency_ms"] == {"value": 4.5, "quality": "measured"}
    assert upf["cpu"] == {"value": 0.30, "quality": "derived"}
    assert upf["prb_utilization"]["quality"] == "substituted"  # not a radio node
    assert frames["router_2"]["metrics"]["cpu"]["quality"] == "substituted"
    assert frames["gnb_3"]["metrics"]["prb_utilization"]["quality"] == "derived"
    assert frames["app_3"]["slice_id"] == "mMTC" and frames["app_3"]["node_type"] == "app"
    assert frames["upf_1"]["timestamp"] == "2026-03-01T12:00:00Z"
    assert frames["upf_1"]["source"] == "open5gs_live"


def test_missing_and_out_of_range_values_are_null_not_invented():
    r = responses(upf={"throughput_mbps": None, "cpu": 1.7, "packet_loss": -0.1})
    upf = by_node(map_responses(T0, r, DataSource.OPEN5GS_LIVE))["upf_1"]["metrics"]
    assert upf["throughput_mbps"] == {"value": None, "quality": "unavailable"}
    assert upf["cpu"] == {"value": None, "quality": "unavailable"}  # 170% is not a fraction
    assert upf["packet_loss"] == {"value": None, "quality": "unavailable"}
    assert upf["memory"]["quality"] == "derived"  # the rest is untouched


def test_node_with_no_data_emits_no_frame():
    assert map_responses(T0, {}, DataSource.OPEN5GS_LIVE) == []


def test_every_mapped_query_exists_and_every_gnb_claim_is_not_radio():
    assert set(METRIC_MAP) == set(NODES)
    for node, mapping in METRIC_MAP.items():
        assert len(mapping) == 6
        for metric, src in mapping.items():
            assert src.query_id in QUERIES and src.note
            # only the probe round trip is read as it is; nothing else claims to be measured
            assert (src.quality.value == "measured") == (metric == "latency_ms"), (node, metric)
    assert "not real PRBs" in METRIC_MAP["gnb_1"]["prb_utilization"].note


def test_mapped_frames_pass_ingestion_validation(client: TestClient):
    rt = client.app.state.runtime
    frames = map_responses(T0, responses(), DataSource.OPEN5GS_LIVE)
    res = rt.ingestion.ingest(frames) if rt.source == DataSource.OPEN5GS_LIVE else None
    assert res is None  # simulation runtime: ingestion source differs, so validate directly
    from app.ingest.validator import validate_raw

    for f in frames:
        v = validate_raw(f, rt.topology)
        assert v.ok, v.reason


# ---- Prometheus client and live adapter -----------------------------------------------------
def prom_transport(values: dict[str, float | None] | None, down: bool = False):
    by_query = {QUERIES[k]: v for k, v in (values or {}).items() if k in QUERIES}

    def handler(request: httpx.Request) -> httpx.Response:
        if down:
            raise httpx.ConnectError("connection refused")
        q = request.url.params["query"]
        return httpx.Response(200, json=vector(by_query.get(q), 1.0))

    return httpx.MockTransport(handler)


def make_adapter(transport) -> PrometheusAdapter:
    return PrometheusAdapter(
        PrometheusClient("http://prom.test:9090", transport=transport),
        interval_s=5.0,
        now=lambda: T0.replace(second=7),
    )


def test_live_adapter_maps_answers_and_records_health():
    adapter = make_adapter(prom_transport(GOOD))
    frames = by_node(adapter.poll())
    assert frames["upf_1"]["timestamp"] == "2026-03-01T12:00:05Z"  # floored to the interval
    assert frames["upf_1"]["source"] == "open5gs_live"
    assert adapter.health.consecutive_failures == 0
    assert adapter.health.context["amf_registered_ues"] == 3
    assert adapter.health.metrics_available == 12 * 6


def test_live_adapter_raises_and_counts_when_prometheus_is_down():
    adapter = make_adapter(prom_transport(None, down=True))
    for n in (1, 2):
        with pytest.raises(SourceUnavailable):
            adapter.poll()
        assert adapter.health.consecutive_failures == n
    assert "connection refused" in (adapter.health.last_error or "")


# ---- recorded session -----------------------------------------------------------------------
def write_session(path: Path, rows: list[dict], *, placeholder=False) -> None:
    header = {
        "type": "header",
        "format": FORMAT_VERSION,
        "placeholder": placeholder,
        "interval_s": 5.0,
        "note": "test",
        "captured_at": "2026-01-01T00:00:00Z",
        "queries": QUERIES,
    }
    lines = [json.dumps(header)] + [json.dumps({"type": "sample", "responses": r}) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_recorded_replay_equals_expected_frames(tmp_path: Path):
    p = tmp_path / "s.jsonl"
    rows = [
        responses(upf={"throughput_mbps": 10.0}),
        responses(upf={"throughput_mbps": 30.0, "latency_ms": None}),
    ]
    write_session(p, rows)
    ad = RecordedSessionAdapter(p, start=T0, interval_s=5.0)
    first, second, third = ad.poll(), ad.poll(), ad.poll()
    # the replay is the same mapper as the live path, so frames are exactly the mapper's output
    assert first == map_responses(T0, rows[0], DataSource.OPEN5GS_RECORDED)
    assert second == map_responses(
        datetime(2026, 3, 1, 12, 0, 5, tzinfo=UTC), rows[1], DataSource.OPEN5GS_RECORDED
    )
    assert by_node(second)["upf_1"]["metrics"]["latency_ms"]["quality"] == "unavailable"
    # looping continues the clock instead of repeating timestamps
    assert third[0]["timestamp"] == "2026-03-01T12:00:10Z"
    assert third[0]["metrics"] == first[0]["metrics"]
    assert all(f["source"] == "open5gs_recorded" for f in first + second + third)
    assert ad.label == "Open5GS recorded session"


def test_placeholder_session_is_marked_everywhere(tmp_path: Path):
    p = tmp_path / "ph.jsonl"
    assert write_placeholder_session(p, samples=10) == 10
    info, samples = read_session(p)
    assert info.placeholder and len(samples) == 10 and "PLACEHOLDER" in info.note
    assert RecordedSessionAdapter(p, start=T0).label.endswith("(placeholder)")
    # the committed fixture is a real capture now, and is labelled as recorded, never placeholder
    committed = read_session(Settings(_env_file=None).session_path)[0]
    assert committed.exists and committed.samples > 0 and committed.error is None
    assert not committed.placeholder


def test_bad_session_files_are_reported_not_crashed(tmp_path: Path):
    missing = RecordedSessionAdapter(tmp_path / "none.jsonl", start=T0)
    assert not missing.available and "not found" in (missing.info.error or "")
    with pytest.raises(SourceUnavailable):
        missing.poll()
    bad = tmp_path / "bad.jsonl"
    bad.write_text("not json\n", encoding="utf-8")
    assert read_session(bad)[0].error


def test_capture_round_trip_replays_to_the_same_frames(tmp_path: Path):
    out = tmp_path / "cap.jsonl"
    client = PrometheusClient("http://prom.test", transport=prom_transport(GOOD))
    sleeps: list[float] = []
    n = capture_session(client, out, duration_s=15, interval_s=5, sleep=sleeps.append)
    assert n == 3 and sleeps == [5, 5]
    info, samples = read_session(out)
    assert not info.placeholder and info.samples == 3
    assert info.captured_at is not None
    replay = RecordedSessionAdapter(out, start=T0, interval_s=5.0).poll()
    assert replay == map_responses(T0, responses(), DataSource.OPEN5GS_RECORDED)
    assert samples[0]["t"].endswith("Z")


# ---- runtime: recorded source, labelling, disconnected scenario -----------------------------
def settings_for(tmp_path: Path, source: str, **kw) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 't.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=0,
        scorer="heuristic",
        data_source=source,
        **kw,
    )


def tick(client: TestClient, n: int = 1) -> None:
    rt = client.app.state.runtime
    for _ in range(n):
        asyncio.run(rt.collector.tick_once())


def source_row(client: TestClient, name: str) -> dict:
    return next(s for s in client.get("/api/sources/status").json() if s["source"] == name)


def test_recorded_session_flows_through_the_app_with_honest_labels(tmp_path: Path):
    p = tmp_path / "s.jsonl"
    write_session(p, [responses()] * 3, placeholder=True)
    client = TestClient(create_app(settings_for(tmp_path, "open5gs_recorded", session_path=p)))
    tick(client, 3)
    state = client.get("/api/state").json()
    assert state["source"] == "open5gs_recorded"
    assert state["source_label"] == "Open5GS recorded session (placeholder)"
    assert "live" not in state["source_label"].lower()
    frames = client.get("/api/telemetry", params={"node": "upf_1"}).json()
    assert frames["frames"], "recorded frames are stored and served"
    row = source_row(client, "open5gs_recorded")
    assert row["active"] and row["placeholder"] and "PLACEHOLDER" in row["detail"]
    assert source_row(client, "open5gs_live")["selectable"]
    # the data-sources page reports what is available, with nothing invented
    avail = {r["metric"]: r for r in client.get("/api/metrics/availability").json()["rows"]}
    assert avail["throughput_mbps"]["quality"] == "derived"
    assert avail["latency_ms"]["quality"] == "measured"
    obs = client.get("/api/observatory").json()
    assert obs["active_kind"] == "simulated"  # a placeholder is never "real Open5GS data"


def test_open5gs_disconnected_scenario(tmp_path: Path):
    """Roadmap failure: Prometheus is down. No fake frames, amber label, offer, fallback."""
    client = TestClient(
        create_app(settings_for(tmp_path, "open5gs_live", prometheus_url="http://127.0.0.1:9"))
    )
    rt = client.app.state.runtime
    rt.adapter = make_adapter(prom_transport(None, down=True))  # connection refused, no network
    tick(client, 2)
    row = source_row(client, "open5gs_live")
    assert row["health"] == "degraded" and not row["offer_fallback"]  # 2 failures: retrying
    tick(client, 1)
    row = source_row(client, "open5gs_live")
    assert row["health"] == "down" and row["offer_fallback"]
    assert row["label"] == "Open5GS live: disconnected"
    assert "nothing is substituted" in row["detail"]
    assert client.get("/api/telemetry").json()["frames"] == []  # no synthetic frames stored
    assert client.get("/api/state").json()["source"] == "open5gs_live"

    # the operator accepts the offer: simulation takes over, labelled as not live
    res = client.post("/api/sources/switch", json={"source": "simulation", "fallback": True})
    assert res.status_code == 200
    sim = next(s for s in res.json() if s["source"] == "simulation")
    assert sim["active"] and sim["fallback_active"]
    assert "not live 5G telemetry" in sim["detail"]
    state = client.get("/api/state").json()
    assert state["source"] == "simulation" and state["source_label"] == "Simulation data"
    tick(client, 2)  # the simulator really runs after the switch
    assert client.get("/api/telemetry").json()["frames"]
    live = next(s for s in res.json() if s["source"] == "open5gs_live")
    assert not live["active"]

    # a manual switch back clears the fallback flag
    client.post("/api/sources/switch", json={"source": "open5gs_recorded"})
    assert not source_row(client, "simulation")["fallback_active"]


def test_live_source_with_working_prometheus_reports_registration(tmp_path: Path):
    client = TestClient(create_app(settings_for(tmp_path, "open5gs_live")))
    rt = client.app.state.runtime
    rt.adapter = make_adapter(prom_transport(GOOD))
    tick(client, 1)
    row = source_row(client, "open5gs_live")
    assert row["health"] == "ok" and row["label"] == "Open5GS live"
    assert "Registered UEs 3" in row["detail"] and "PDU sessions 3" in row["detail"]
    assert "8 targets up" in row["detail"]
    assert client.get("/api/state").json()["source_label"] == "Open5GS live"


def test_missing_session_file_offers_fallback(tmp_path: Path):
    client = TestClient(
        create_app(settings_for(tmp_path, "open5gs_recorded", session_path=tmp_path / "no.jsonl"))
    )
    tick(client, 1)
    row = source_row(client, "open5gs_recorded")
    assert row["health"] == "down" and row["offer_fallback"] and "not found" in row["detail"]


def test_upload_cannot_be_made_the_active_source(client: TestClient):
    assert client.post("/api/sources/switch", json={"source": "upload"}).status_code == 409


def test_incidents_carry_their_source(tmp_path: Path):
    """Audit shows which source each incident used: switch sources and compare."""
    client = TestClient(create_app(settings_for(tmp_path, "simulation")))
    client.post("/api/sim/step", json={"steps": 40})  # warm the baseline first
    client.post(
        "/api/sim/inject",
        json={"fault_type": "congestion", "node_id": "upf_1", "severity": 0.9, "duration_s": 600},
    )
    client.post("/api/sim/step", json={"steps": 60})
    incs = client.get("/api/incidents").json()["incidents"]
    assert incs and all(i["source"] == "simulation" for i in incs)
    decisions = client.get("/api/audit/decisions").json()["decisions"]
    assert decisions and all(d["source"] == "simulation" for d in decisions)
