"""Stage 9: the real lab. Mapping on captured responses, recorded replay of the real capture,
fault plan and control allow-lists, ground-truth parity, live injection through a fake lab, and
(only when the lab is running) the live adapter against it."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config_loader import load_topology
from app.ingest.open5gs import (
    NODES,
    PrometheusAdapter,
    PrometheusClient,
    RecordedSessionAdapter,
    SourceUnavailable,
    map_responses,
    read_session,
)
from app.ingest.validator import validate_raw
from app.lab import plan
from app.lab.client import LabAgent, LabUnavailable, ground_truth_from
from app.lab.control import SCRIPT_DIR, SCRIPTS, LabControl, command_for
from app.main import create_app
from app.schemas.enums import DataSource, FaultType
from app.schemas.simulation import GroundTruth, InjectRequest
from app.settings import Settings
from app.sim.engine import Simulator

T0 = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)
SAMPLE = Path(__file__).parent / "fixtures" / "prometheus_lab_sample.json"
SESSION = Settings(_env_file=None).session_path
HEADERS = {"X-Nexus-Lab": "1"}


def captured(name: str) -> dict:
    """Prometheus answers saved from the real lab."""
    return json.loads(SAMPLE.read_text(encoding="utf-8"))[name]


def metrics_of(responses: dict, node: str) -> dict:
    frames = map_responses(T0, responses, DataSource.OPEN5GS_LIVE)
    return next(f for f in frames if f["node_id"] == node)["metrics"]


# ---- mapping on real answers ----------------------------------------------------------------
def test_captured_responses_give_all_six_kpis_for_all_twelve_nodes():
    frames = map_responses(T0, captured("healthy"), DataSource.OPEN5GS_LIVE)
    assert [f["node_id"] for f in frames] == list(NODES)
    topology = load_topology()
    for f in frames:
        v = validate_raw(f, topology)
        assert v.ok, v.reason
        assert all(m["value"] is not None for m in f["metrics"].values()), f["node_id"]
    assert metrics_of(captured("healthy"), "upf_1")["latency_ms"]["quality"] == "measured"
    assert metrics_of(captured("healthy"), "router_1")["cpu"]["quality"] == "substituted"
    assert metrics_of(captured("healthy"), "gnb_1")["prb_utilization"]["quality"] == "derived"


def test_captured_congestion_shows_on_the_congested_upf():
    before = metrics_of(captured("healthy"), "upf_1")
    during = metrics_of(captured("congestion_upf_1"), "upf_1")
    assert during["latency_ms"]["value"] > 3 * before["latency_ms"]["value"]
    assert during["packet_loss"]["value"] > 0.02 > before["packet_loss"]["value"]
    assert during["prb_utilization"]["value"] > 0.9


def test_every_node_of_the_topology_is_mapped():
    assert {n.id for n in load_topology().nodes} == set(NODES) == set(plan.NODES)


# ---- the committed real capture -------------------------------------------------------------
def test_committed_session_is_a_real_capture_with_ground_truth():
    info, samples = read_session(SESSION)
    assert not info.placeholder and info.error is None and len(samples) >= 40
    assert SESSION.stat().st_size < 1_000_000  # small enough to commit
    header = json.loads(SESSION.read_text(encoding="utf-8").splitlines()[0])
    gt = GroundTruth.model_validate(header["ground_truth"])
    assert gt.node_id == "upf_1" and gt.fault_type == FaultType.CONGESTION


def test_recorded_replay_of_the_real_capture_equals_the_mapper_output():
    _, samples = read_session(SESSION)
    adapter = RecordedSessionAdapter(SESSION, start=T0, interval_s=5.0)
    assert adapter.label == "Open5GS recorded session"
    for i in range(3):
        ts = datetime(2026, 3, 1, 12, 0, 5 * i, tzinfo=UTC)
        expected = map_responses(ts, samples[i]["responses"], DataSource.OPEN5GS_RECORDED)
        assert adapter.poll() == expected and len(expected) == 12


def test_demo_a_on_the_recorded_capture(tmp_path: Path):
    """The whole chain on real lab data: alert, localise upf_1, diagnose, gate, simulate, audit."""
    client = TestClient(create_app(settings_for(tmp_path, "open5gs_recorded")))
    rt = client.app.state.runtime
    for _ in range(46):
        asyncio.run(rt.collector.tick_once())
    incidents = client.get("/api/incidents").json()["incidents"]
    assert len(incidents) == 1
    inc = incidents[0]
    assert (
        inc["source"] == "open5gs_recorded"
        and inc["localisation"]["ranked"][0]["node_id"] == "upf_1"
    )
    decisions = client.get("/api/audit/decisions").json()["decisions"]
    assert decisions and decisions[0]["source"] == "open5gs_recorded"
    assert decisions[0]["fault_type"] == "congestion"


# ---- fault plan and control allow-lists -----------------------------------------------------
@pytest.mark.parametrize("fault", plan.FAULT_TYPES)
@pytest.mark.parametrize("node", ["gnb_1", "router_2", "upf_3", "app_1"])
def test_every_fault_has_a_description_for_every_node_type(fault: str, node: str):
    plan.validate(fault, node, 0.7, 60)
    text = plan.describe(fault, node, 0.7)
    assert node.split("_")[0] in text or "flood" in text


@pytest.mark.parametrize(
    "args",
    [
        ("reboot", "upf_1", 0.5, 60),
        ("congestion", "upf_9", 0.5, 60),
        ("congestion", "upf_1; rm -rf /", 0.5, 60),
        ("congestion", "upf_1", 5.0, 60),
        ("congestion", "upf_1", 0.5, 99999),
    ],
)
def test_plan_refuses_anything_outside_the_allow_lists(args):
    with pytest.raises(ValueError):
        plan.validate(*args)


def test_control_runs_only_the_three_fixed_scripts():
    assert set(SCRIPTS) == {"start", "stop", "check"}
    for action, script in SCRIPTS.items():
        argv = command_for(action)
        assert argv[0] == "powershell" and argv[-1] == str(SCRIPT_DIR / script)
        assert (SCRIPT_DIR / script).is_file()
    with pytest.raises(KeyError):
        command_for("start; Remove-Item x")


def test_control_reports_the_job_and_refuses_a_second_one():
    import threading

    release = threading.Event()

    def runner(argv, log_path):
        log_path.write_text("[ OK ] one\n[FAIL] two\n", encoding="utf-8")
        release.wait(5)
        return 1

    control = LabControl(runner)
    assert control.job() is None
    assert control.start("check").running
    with pytest.raises(RuntimeError):
        control.start("stop")
    release.set()
    for _ in range(100):
        if not control.job().running:
            break
        threading.Event().wait(0.02)
    job = control.job()
    assert job.exit_code == 1 and job.output == ["[ OK ] one", "[FAIL] two"]


# ---- ground-truth parity ---------------------------------------------------------------------
def agent_record(**over) -> dict:
    return {
        "number": 7,
        "scenario_id": plan.scenario_id("congestion", "upf_1", 7),
        "fault_type": "congestion",
        "node_id": "upf_1",
        "severity": 0.7,
        "duration_s": 60.0,
        **over,
    }


def test_lab_ground_truth_has_the_simulator_format():
    topology = load_topology()
    sim = Simulator(topology, seed=42, interval_s=5.0)
    simulated = sim.inject(FaultType.CONGESTION, "upf_1", 0.7, 60)
    real = ground_truth_from(agent_record(), topology, injected_at=T0)
    assert isinstance(real, GroundTruth)
    assert set(real.model_dump()) == set(simulated.model_dump())
    assert real.affected_nodes == simulated.affected_nodes
    assert real.scenario_id == "SCN-lab_congestion_upf_1-007"
    assert (real.ends_at - real.injected_at).total_seconds() == 60


# ---- live source with a fake lab -------------------------------------------------------------
def settings_for(tmp_path: Path, source: str, **kw) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 't.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=0,
        data_source=source,
        lab_model_dir=tmp_path / "no_lab_model",
        **kw,
    )


class FakeLab:
    """Answers like the agent and Prometheus, replaying the captured healthy and fault samples."""

    def __init__(self) -> None:
        self.faulty = False
        self.posts: list[tuple[str, dict]] = []

    def agent(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-nexus-lab"]
        if request.url.path == "/faults":
            body = json.loads(request.content)
            self.posts.append((request.url.path, body))
            self.faulty = True
            return httpx.Response(200, json={"record": agent_record(**body)})
        if request.url.path == "/faults/clear":
            self.faulty = False
            return httpx.Response(200, json={"cleared": []})
        return httpx.Response(404, json={"error": "no"})

    def prometheus(self, request: httpx.Request) -> httpx.Response:
        from app.ingest.open5gs import QUERIES

        sample = captured("congestion_upf_1" if self.faulty else "healthy")
        qid = next(k for k, v in QUERIES.items() if v == request.url.params["query"])
        return httpx.Response(200, json=sample[qid])


def live_client(tmp_path: Path, lab: FakeLab) -> TestClient:
    client = TestClient(create_app(settings_for(tmp_path, "open5gs_live")))
    rt = client.app.state.runtime
    clock = {"t": 0}

    def now() -> datetime:
        clock["t"] += 5
        return datetime.fromtimestamp(T0.timestamp() + clock["t"], UTC)

    rt.adapter = PrometheusAdapter(
        PrometheusClient("http://prom.test", transport=httpx.MockTransport(lab.prometheus)), now=now
    )
    rt.lab_agent = LabAgent("http://agent.test", transport=httpx.MockTransport(lab.agent))
    return client


def ticks(client: TestClient, n: int) -> None:
    for _ in range(n):
        asyncio.run(client.app.state.runtime.collector.tick_once())


def test_real_fault_injection_through_the_app_and_real_versus_injected(tmp_path: Path):
    lab = FakeLab()
    client = live_client(tmp_path, lab)
    ticks(client, 30)
    body = {"fault_type": "congestion", "node_id": "upf_1", "severity": 0.7, "duration_s": 60}

    plan_now = client.post("/api/faults/plan", json=body).json()
    assert plan_now["real"] and plan_now["acting_on"] == "Open5GS live lab"
    assert "tc rate limit" in plan_now["description"]
    assert client.get("/api/lab/real-vs-injected").json()["available"] is False

    assert client.post("/api/sim/inject", json=body).status_code == 403  # header required
    assert lab.posts == []
    res = client.post("/api/sim/inject", json=body, headers=HEADERS)
    assert res.status_code == 200
    assert res.json()["ground_truth"]["scenario_id"] == "SCN-lab_congestion_upf_1-007"
    assert lab.posts[0][1]["node_id"] == "upf_1"
    assert client.get("/api/state").json()["active_faults"][0]["node_id"] == "upf_1"

    ticks(client, 8)
    rvi = client.get("/api/lab/real-vs-injected").json()
    assert rvi["available"] and rvi["active"] and rvi["source_label"] == "Open5GS live"
    assert rvi["ground_truth"]["node_id"] == "upf_1" and rvi["ranked_source"] == "upf_1"
    assert rvi["injected_rank"] == 1 and rvi["fault_to_alert_s"] is not None
    assert rvi["alert_to_audit_s"] is not None
    assert client.post("/api/sim/clear", headers=HEADERS).json()["cleared"] == 1


def test_simulation_plan_and_no_real_card_on_simulation(client: TestClient):
    body = {"fault_type": "packet_loss", "node_id": "router_1", "severity": 0.5, "duration_s": 60}
    p = client.post("/api/faults/plan", json=body).json()
    assert not p["real"] and p["acting_on"] == "Simulation" and "Simulated" in p["description"]
    assert client.get("/api/lab/real-vs-injected").json()["available"] is False


def test_lab_unreachable_is_reported_not_invented(tmp_path: Path):
    client = TestClient(
        create_app(settings_for(tmp_path, "open5gs_live", lab_agent_url="http://127.0.0.1:9"))
    )
    status = client.get("/api/lab/status").json()
    assert status["up"] is False and status["services"] == [] and status["slices"] == []
    body = {"fault_type": "congestion", "node_id": "upf_1", "severity": 0.7, "duration_s": 60}
    assert client.post("/api/sim/inject", json=body, headers=HEADERS).status_code == 503
    assert client.get("/api/state").json()["active_faults"] == []
    with pytest.raises(LabUnavailable):
        client.app.state.runtime.lab_agent.status(timeout_s=1)


def test_lab_actions_need_the_header_and_a_known_name(client: TestClient):
    client.app.state.runtime.lab_control = LabControl(lambda argv, log_path: 0)
    assert client.post("/api/lab/start").status_code == 403
    assert client.post("/api/lab/format-disk", headers=HEADERS).status_code == 422
    assert client.post("/api/lab/check", headers=HEADERS).status_code == 200


def test_source_health_and_node_quality_rows(tmp_path: Path):
    client = TestClient(create_app(settings_for(tmp_path, "open5gs_recorded")))
    for _ in range(3):
        asyncio.run(client.app.state.runtime.collector.tick_once())
    rows = {r["source"]: r for r in client.get("/api/sources/health").json()}
    assert (
        rows["open5gs_recorded"]["frames_per_min"] == 3
        and rows["simulation"]["frames_per_min"] == 0
    )
    nodes = client.get("/api/metrics/availability").json()["nodes"]
    assert len(nodes) == 72
    prb = next(r for r in nodes if r["node_id"] == "upf_1" and r["metric"] == "prb_utilization")
    assert prb["quality"] == "substituted" and "stands in" in prb["method"]


# ---- the running lab (skipped when WSL or the lab is down) ----------------------------------
def test_live_adapter_against_the_real_lab():
    adapter = PrometheusAdapter(PrometheusClient("http://localhost:9090", timeout_s=2))
    try:
        frames = adapter.poll()
    except SourceUnavailable as e:
        pytest.skip(f"Real lab not running (start it with scripts/lab/up.ps1): {e}")
    if len(frames) != 12:
        pytest.skip("Prometheus on :9090 is not the lab's (no nexus-lab metrics)")
    topology = load_topology()
    assert all(validate_raw(f, topology).ok for f in frames)
    assert adapter.health.context["amf_registered_ues"] == 3
    assert adapter.health.context["smf_pdu_sessions"] == 3


def test_injection_request_limits_match_the_lab():
    with pytest.raises(ValueError):
        plan.validate(
            "congestion", "upf_1", 0.5, InjectRequest.model_fields["duration_s"].default * 100
        )
