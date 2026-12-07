"""HTTP and WebSocket routes (T12, T38)."""

import asyncio
import json
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from . import monitoring, storage, uploads
from .bench.reasoner import completion
from .config_loader import Topology
from .detect.alerts import risk_class
from .diagnosis.rephrase import rephrase
from .lab.client import LabUnavailable
from .lab.report import with_lab
from .ml.forecast import LONG_POINTS
from .observatory import build_observatory
from .provenance import build_provenance
from .runtime import Runtime
from .schemas.api import (
    AlertsResponse,
    AuditDecisionsResponse,
    AuditEventsResponse,
    AuditExport,
    HelloMessage,
    IncidentsResponse,
    SimInfo,
    StateResponse,
    TelemetryResponse,
)
from .schemas.bench import BenchmarkReport, ResultFile
from .schemas.causal import CausalGraphResponse
from .schemas.common import INCIDENT_ID_RE, NODE_ID_RE, utcnow
from .schemas.detect import Neighbourhood, NodeDetail, NodeIncidentRef
from .schemas.enums import DataSource, IncidentStatus, SafetyDecision
from .schemas.explain import Explanation, RephraseRequest, RephraseResult
from .schemas.forecast import Forecast
from .schemas.incident import Incident
from .schemas.lab import (
    FaultPlan,
    LabAction,
    LabJob,
    LabStatus,
    RealVsInjected,
    SourceHealthRow,
)
from .schemas.model import MetricGraphResponse, ModelInfo
from .schemas.simulation import (
    ClearResponse,
    InjectRequest,
    InjectResponse,
    StepRequest,
    StepResponse,
)
from .schemas.source import SourceStatus, SwitchRequest
from .schemas.stage5 import (
    LiveMonitoring,
    LlmSelect,
    LlmSetting,
    MetricAvailability,
    Observatory,
    Provenance,
    UploadResult,
    UploadsResponse,
)
from .topology.graph import PropertyGraph

log = logging.getLogger("nexus.api")
router = APIRouter(prefix="/api")
BOOTSTRAP_TICKS = 60
MAX_LIMIT = 5000


def rt_of(request: Request) -> Runtime:
    return request.app.state.runtime


@router.get("/state", response_model=StateResponse, tags=["telemetry"])
def get_state(request: Request, since: datetime | None = None) -> StateResponse:
    """Latest data; with `since` only frames strictly after it (reconnect catch-up)."""
    if since is not None and (since.tzinfo is None or since.utcoffset() is None):
        raise HTTPException(422, "since must include a timezone, for example 2026-01-01T00:00:00Z")
    rt = rt_of(request)
    with rt.session_factory() as s:
        if since is None:
            frames = storage.recent_ticks(s, rt.source.value, BOOTSTRAP_TICKS)
        else:
            frames, _ = storage.query_frames(
                s, source=rt.source.value, since=since, limit=MAX_LIMIT
            )
    sim = None
    simulator = rt.simulator  # read once: a source switch can replace it while we answer
    if simulator is not None:
        sim = SimInfo(
            seed=simulator.seed,
            interval_s=rt.interval_s,
            speed=rt.speed,
            running=rt.collector.running,
            tick=simulator.tick,
        )
    return StateResponse(
        server_time=utcnow(),
        source=rt.source,
        source_label=rt.source_label,
        fallback_active=False,
        seq=rt.seq,
        latest_timestamp=frames[-1].timestamp if frames else rt.latest_timestamp,
        frames=frames,
        active_faults=rt.active_faults(),
        sim=sim,
        predictions=list(dict(rt.engine.latest).values()),
        engine=rt.engine.info(),
    )


@router.get("/telemetry", response_model=TelemetryResponse, tags=["telemetry"])
def get_telemetry(
    request: Request,
    node: str | None = Query(default=None, description="Node id such as upf_1"),
    slice: str | None = Query(default=None, description="Slice id such as eMBB"),
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=MAX_LIMIT),
) -> TelemetryResponse:
    if node is not None and not NODE_ID_RE.match(node):
        raise HTTPException(422, f"node {node!r} must look like 'upf_1'")
    for name, ts in (("since", since), ("until", until)):
        if ts is not None and (ts.tzinfo is None or ts.utcoffset() is None):
            raise HTTPException(422, f"{name} must include a timezone")
    rt = rt_of(request)
    with rt.session_factory() as s:
        frames, truncated = storage.query_frames(
            s,
            node=node,
            slice_id=slice,
            source=rt.source.value,  # uploaded frames are a separate source (T56)
            since=since,
            until=until,
            limit=limit,
        )
    return TelemetryResponse(frames=frames, limit=limit, truncated=truncated)


@router.get("/topology", response_model=Topology, tags=["topology"])
def get_topology(request: Request) -> Topology:
    return rt_of(request).topology


def _merged_incidents(rt: Runtime, **filters) -> list[Incident]:
    """Stored incidents, with the in-memory live copy replacing its stored version."""
    with rt.session_factory() as s:
        stored = storage.list_incidents(s, **filters)
    live = {i.id: i for i in rt.engine.incidents.incidents.values()}
    return [live.get(i.id, i) for i in stored]


@router.get("/incidents", response_model=IncidentsResponse, tags=["incidents"])
async def list_incidents(
    request: Request,
    status: IncidentStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> IncidentsResponse:
    rt = rt_of(request)
    return IncidentsResponse(
        incidents=_merged_incidents(rt, status=status.value if status else None, limit=limit)
    )


@router.get("/incidents/{incident_id}", response_model=Incident, tags=["incidents"])
async def get_incident(request: Request, incident_id: str) -> Incident:
    if not INCIDENT_ID_RE.match(incident_id):
        raise HTTPException(422, f"incident id {incident_id!r} must look like 'INC-001'")
    rt = rt_of(request)
    live = rt.engine.incidents.incidents.get(incident_id)
    if live is not None:
        return live
    with rt.session_factory() as s:
        inc = storage.get_incident(s, incident_id)
    if inc is None:
        raise HTTPException(404, f"No incident {incident_id}. Open the list at /api/incidents.")
    return inc


@router.post("/incidents/{incident_id}/diagnose", response_model=Incident, tags=["incidents"])
async def diagnose_incident(request: Request, incident_id: str) -> Incident:
    """Run diagnosis, the safety gate, simulation and audit again for a live incident.

    The decision is appended to the audit trail; earlier records are never changed.
    """
    if not INCIDENT_ID_RE.match(incident_id):
        raise HTTPException(422, f"incident id {incident_id!r} must look like 'INC-001'")
    rt = rt_of(request)
    try:
        outcome = await asyncio.to_thread(rt.diagnose_now, incident_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if outcome is None:
        raise HTTPException(
            404,
            f"No live incident {incident_id}. Only incidents seen by this run can be re-diagnosed.",
        )
    return outcome.incident


def _check_incident_filter(incident: str | None) -> None:
    if incident is not None and not INCIDENT_ID_RE.match(incident):
        raise HTTPException(422, f"incident {incident!r} must look like 'INC-001'")


@router.get("/audit/decisions", response_model=AuditDecisionsResponse, tags=["audit"])
async def audit_decisions(
    request: Request,
    incident: str | None = None,
    decision: SafetyDecision | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> AuditDecisionsResponse:
    _check_incident_filter(incident)
    rt = rt_of(request)
    with rt.session_factory() as s:
        rows = storage.list_decisions(
            s, incident_id=incident, decision=decision.value if decision else None, limit=limit
        )
    return AuditDecisionsResponse(decisions=rows)


@router.get("/audit/events", response_model=AuditEventsResponse, tags=["audit"])
async def audit_events(
    request: Request,
    incident: str | None = None,
    limit: int = Query(default=500, ge=1, le=2000),
) -> AuditEventsResponse:
    _check_incident_filter(incident)
    rt = rt_of(request)
    with rt.session_factory() as s:
        return AuditEventsResponse(
            events=storage.list_audit_events(s, incident_id=incident, limit=limit)
        )


@router.get("/audit/export", response_model=AuditExport, tags=["audit"])
async def audit_export(request: Request, incident: str | None = None) -> AuditExport:
    _check_incident_filter(incident)
    rt = rt_of(request)
    with rt.session_factory() as s:
        return AuditExport(
            exported_at=utcnow(),
            source_label=rt.source_label,
            decisions=storage.list_decisions(s, incident_id=incident, limit=1000),
            events=storage.list_audit_events(s, incident_id=incident, limit=2000),
        )


@router.get("/alerts", response_model=AlertsResponse, tags=["incidents"])
async def list_alerts(
    request: Request,
    node: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
) -> AlertsResponse:
    if node is not None and not NODE_ID_RE.match(node):
        raise HTTPException(422, f"node {node!r} must look like 'upf_1'")
    rt = rt_of(request)
    with rt.session_factory() as s:
        alerts = storage.list_alerts(s, limit=limit, node=node)
    live = {a.id: a for a in rt.engine.alerts.active_alerts()}
    return AlertsResponse(alerts=[live.get(a.id, a) for a in alerts])


def _node_or_404(rt: Runtime, node_id: str):
    if not NODE_ID_RE.match(node_id):
        raise HTTPException(422, f"node {node_id!r} must look like 'upf_1'")
    node = next((n for n in rt.topology.nodes if n.id == node_id), None)
    if node is None:
        raise HTTPException(404, f"Unknown node {node_id!r}; pick a node from /api/topology.")
    return node


@router.get("/nodes/{node_id}", response_model=NodeDetail, tags=["topology"])
async def get_node(request: Request, node_id: str) -> NodeDetail:
    rt = rt_of(request)
    node = _node_or_404(rt, node_id)
    eng = rt.engine
    frame = eng.latest_frames.get(node_id)
    pred = eng.latest.get(node_id)
    live_inc = eng.incidents.live()
    active = next(
        (
            i
            for i in sorted(live_inc, key=lambda i: i.id, reverse=True)
            if i.node_id == node_id
            or any(a.node_id == node_id for a in i.alerts)
            or (i.localisation and i.localisation.top == node_id)
        ),
        None,
    )
    history = []
    for inc in _merged_incidents(rt, limit=200):
        involved = (
            inc.node_id == node_id
            or any(a.node_id == node_id for a in inc.alerts)
            or (inc.localisation is not None and inc.localisation.top == node_id)
        )
        if involved:
            history.append(
                NodeIncidentRef(
                    id=inc.id,
                    status=inc.status,
                    title=inc.title,
                    opened_at=inc.opened_at,
                    closed_at=inc.closed_at,
                )
            )
    return NodeDetail(
        node_id=node_id,
        node_type=node.type,
        slice_id=node.slice_id,
        timestamp=frame.timestamp if frame else None,
        metrics=frame.metrics if frame else None,
        prediction=pred,
        risk_class=risk_class(pred.score, rt.scoring.alerts) if pred else None,
        status_note=None if pred else (eng.node_note(node_id) or "No prediction yet"),
        active_incident_id=active.id if active else None,
        ranked_source_in_incident=bool(
            active and active.localisation and active.localisation.top == node_id
        ),
        incidents=history,
        neighbours=eng.neighbours(node_id, 2),
    )


@router.get("/model", response_model=ModelInfo, tags=["intelligence"])
async def get_model(request: Request) -> ModelInfo:
    """Which mechanism scores nodes now, the model identity and calibration, or why we fell back."""
    return rt_of(request).intelligence.model_info()


@router.get("/metric-graph", response_model=MetricGraphResponse, tags=["intelligence"])
async def get_metric_graph(request: Request) -> MetricGraphResponse:
    """Plausible metric relationships (correlation within directional priors), never causation."""
    return rt_of(request).intelligence.metric_graph()


@router.get("/causal-graph", response_model=CausalGraphResponse, tags=["intelligence"])
async def get_causal_graph(request: Request) -> CausalGraphResponse:
    """NOTEARS metric graph for the active data source: plausible, not proven causal (T83)."""
    return rt_of(request).intelligence.causal


@router.get(
    "/incidents/{incident_id}/explanation", response_model=Explanation, tags=["intelligence"]
)
async def get_explanation(request: Request, incident_id: str) -> Explanation:
    if not INCIDENT_ID_RE.match(incident_id):
        raise HTTPException(422, f"incident id {incident_id!r} must look like 'INC-001'")
    rt = rt_of(request)
    inc = rt.engine.incidents.incidents.get(incident_id)
    if inc is None:
        with rt.session_factory() as s:
            inc = storage.get_incident(s, incident_id)
    if inc is None:
        raise HTTPException(404, f"No incident {incident_id}. Open the list at /api/incidents.")
    return await asyncio.to_thread(rt.intelligence.explain, inc, rt.engine, rt.source_label)


@router.get("/incidents/{incident_id}/provenance", response_model=Provenance, tags=["intelligence"])
async def get_provenance(request: Request, incident_id: str) -> Provenance:
    """Trace of one incident: telemetry source to safety decision, with checkpoint identity."""
    if not INCIDENT_ID_RE.match(incident_id):
        raise HTTPException(422, f"incident id {incident_id!r} must look like 'INC-001'")
    rt = rt_of(request)
    inc = rt.engine.incidents.incidents.get(incident_id)
    if inc is None:
        with rt.session_factory() as s:
            inc = storage.get_incident(s, incident_id)
    if inc is None:
        raise HTTPException(404, f"No incident {incident_id}. Open the list at /api/incidents.")

    def _build() -> Provenance:
        label = rt.source_label
        expl = rt.intelligence.explain(inc, rt.engine, label)
        return build_provenance(
            inc, expl, rt.intelligence.model_info(), label, rt.intelligence.causal
        )

    return await asyncio.to_thread(_build)


@router.get("/observatory", response_model=Observatory, tags=["sources"])
async def get_observatory(request: Request) -> Observatory:
    """Active versus shadow telemetry: composition, distributions, Jensen-Shannon divergence."""
    rt = rt_of(request)

    def _build() -> Observatory:
        with rt.session_factory() as s:
            return build_observatory(
                s, rt.source, recorded_is_placeholder=rt._session_info().placeholder
            )

    return await asyncio.to_thread(_build)


@router.get("/benchmarks", response_model=BenchmarkReport, tags=["audit"])
async def get_benchmarks(request: Request) -> BenchmarkReport:
    """Offline benchmark results (never live monitoring). Reads results/benchmarks.json."""
    path = rt_of(request).intelligence.results_dir / "benchmarks.json"
    if not path.is_file():
        return BenchmarkReport(
            available=False,
            note="No benchmark has been run. Run scripts/run_benchmarks.py (see docs/EVALUATION_REPORT.md).",
        )
    try:
        raw = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))
        report = BenchmarkReport(
            available=True,
            **{k: raw[k] for k in BenchmarkReport.model_fields if k in raw and k != "available"},
        )
    except (OSError, ValueError, KeyError):
        return BenchmarkReport(available=False, note="results/benchmarks.json could not be read.")
    lab_raw, _ = await asyncio.to_thread(
        _read_result, rt_of(request), "lab_eval.json", "scripts/eval_lab.py"
    )
    if lab_raw is not None:
        try:
            report.targets = with_lab(report.targets, lab_raw)
            report.lab = lab_raw
        except (KeyError, TypeError, ZeroDivisionError):
            log.warning("results/lab_eval.json is not in the expected shape; not shown")
    llm_raw, _ = await asyncio.to_thread(
        _read_result, rt_of(request), "diagnosis_llm.json", "scripts/run_diag_benchmark.py"
    )
    if llm_raw is not None:
        report.diagnosis_llm = {k: v for k, v in llm_raw.items() if k != "cases"}
        try:
            report.diagnosis_llm["completion"] = await asyncio.to_thread(
                completion,
                llm_raw,
                rt_of(request).intelligence.results_dir / "diagnosis_llm_rows.jsonl",
                rt_of(request).settings.lab_model_dir,
            )
        except (OSError, KeyError, TypeError):
            log.warning("the reasoner benchmark's completeness could not be checked")
    return report


def _read_result(rt: Runtime, name: str, hint: str) -> tuple[dict | None, str]:
    path = rt.intelligence.results_dir / name
    if not path.is_file():
        return None, f"{name} does not exist. Run {hint} (see docs/EVALUATION_REPORT.md)."
    try:
        return json.loads(path.read_text(encoding="utf-8")), ""
    except (OSError, ValueError):
        return None, f"{name} could not be read."


@router.get("/ablations", response_model=ResultFile, tags=["audit"])
async def get_ablations(request: Request) -> ResultFile:
    """Ablation results (held-out scenarios only). Reads results/ablations.json."""
    raw, note = await asyncio.to_thread(
        _read_result, rt_of(request), "ablations.json", "scripts/run_ablations.py"
    )
    if raw is None:
        return ResultFile(available=False, note=note)
    return ResultFile(available=True, generated_at=raw.get("generated_at"), data=raw)


@router.get("/performance", response_model=ResultFile, tags=["audit"])
async def get_performance(request: Request) -> ResultFile:
    """Repeated-run system performance and backend line coverage, from results/."""
    rt = rt_of(request)
    raw, note = await asyncio.to_thread(
        _read_result, rt, "performance.json", "scripts/run_performance.py"
    )
    cov, _ = await asyncio.to_thread(_read_result, rt, "coverage.json", "scripts/cov_report.py")
    if raw is None:
        return ResultFile(available=False, note=note, coverage=cov or {})
    return ResultFile(
        available=True, generated_at=raw.get("generated_at"), data=raw, coverage=cov or {}
    )


@router.get("/monitoring", response_model=LiveMonitoring, tags=["audit"])
async def get_monitoring(request: Request) -> LiveMonitoring:
    rt = rt_of(request)
    return await asyncio.to_thread(monitoring.live_monitoring, rt, rt.source_label)


@router.get("/metrics/availability", response_model=MetricAvailability, tags=["sources"])
async def get_metric_availability(request: Request) -> MetricAvailability:
    rt = rt_of(request)
    return await asyncio.to_thread(monitoring.metric_availability, rt, rt.source_label)


@router.get("/llm", response_model=LlmSetting, tags=["sources"])
def get_llm(request: Request) -> LlmSetting:
    return rt_of(request).llm_setting()


@router.post("/llm/select", response_model=LlmSetting, tags=["sources"])
def select_llm(request: Request, body: LlmSelect) -> LlmSetting:
    rt = rt_of(request)
    try:
        rt.select_llm(body.provider)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return rt.llm.setting()


@router.post("/explain/rephrase", response_model=RephraseResult, tags=["intelligence"])
async def explain_rephrase(request: Request, body: RephraseRequest) -> RephraseResult:
    """Stage 11 (T101): reword a template explanation with the local model, on request only.

    Runs off the event loop with the reasoner's time budget; any failure returns the template text.
    """
    return await asyncio.to_thread(rephrase, rt_of(request).llm, body)


async def _read_capped(request: Request) -> bytes:
    """Read the request body, refusing anything over the 10 MB limit before it is all in memory."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > uploads.MAX_BYTES:
        raise HTTPException(413, "The file is larger than 10 MB.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > uploads.MAX_BYTES:
            raise HTTPException(413, "The file is larger than 10 MB.")
        chunks.append(chunk)
    return b"".join(chunks)


def _upload_response(result: UploadResult) -> JSONResponse:
    return JSONResponse(
        status_code=200 if result.accepted else 422, content=result.model_dump(mode="json")
    )


@router.get("/uploads", response_model=UploadsResponse, tags=["sources"])
def get_uploads(request: Request) -> UploadsResponse:
    rt = rt_of(request)
    with rt.session_factory() as s:
        return UploadsResponse(
            uploads=uploads.list_uploads(s),
            max_bytes=uploads.MAX_BYTES,
            telemetry_columns=uploads.TELEMETRY_COLUMNS,
            topology_in_use=uploads.uploaded_topology(s) is not None,
        )


@router.post(
    "/upload/telemetry",
    response_model=UploadResult,
    responses={422: {"model": UploadResult}},
    tags=["sources"],
)
async def upload_telemetry(request: Request, filename: str = Query(max_length=200)):
    """CSV or JSON telemetry as the raw request body. All or nothing; never executed."""
    rt = rt_of(request)
    data = await _read_capped(request)

    def _run() -> UploadResult:
        with rt.session_factory() as s:
            topo = uploads.uploaded_topology(s) or rt.topology
            return uploads.ingest_telemetry(s, topo, filename, data)

    return _upload_response(await asyncio.to_thread(_run))


@router.post(
    "/upload/topology",
    response_model=UploadResult,
    responses={422: {"model": UploadResult}},
    tags=["sources"],
)
async def upload_topology(request: Request, filename: str = Query(max_length=200)):
    rt = rt_of(request)
    data = await _read_capped(request)

    def _run() -> UploadResult:
        with rt.session_factory() as s:
            return uploads.ingest_topology(s, filename, data)

    return _upload_response(await asyncio.to_thread(_run))


@router.get("/forecast/{node_id}", response_model=Forecast, tags=["intelligence"])
async def get_forecast(request: Request, node_id: str) -> Forecast:
    """Trend forecast from real timestamps with SLA checks. An estimate, not a fault prediction."""
    rt = rt_of(request)
    node = _node_or_404(rt, node_id)

    def _build() -> Forecast:
        with rt.session_factory() as s:
            frames, _ = storage.query_frames(
                s, node=node_id, source=rt.source.value, limit=LONG_POINTS
            )
        return rt.intelligence.forecast(node_id, node.slice_id, frames[-LONG_POINTS:], rt.engine)

    return await asyncio.to_thread(_build)


@router.get("/topology/neighbourhood", response_model=Neighbourhood, tags=["topology"])
async def get_neighbourhood(
    request: Request,
    node: str = Query(description="Node id such as upf_1"),
    hops: int = Query(default=2, ge=1, le=4),
) -> Neighbourhood:
    rt = rt_of(request)
    _node_or_404(rt, node)
    risks = {n: p.score for n, p in dict(rt.engine.latest).items()}
    with rt.session_factory() as s:
        return PropertyGraph(s).neighbourhood(node, hops, risks)


@router.get("/sources/status", response_model=list[SourceStatus], tags=["sources"])
def get_sources_status(request: Request) -> list[SourceStatus]:
    return rt_of(request).sources_status()


@router.post("/sources/switch", response_model=list[SourceStatus], tags=["sources"])
async def switch_source(request: Request, body: SwitchRequest) -> list[SourceStatus]:
    """Make another source active (simulation, Open5GS live or the recorded session)."""
    rt = rt_of(request)
    if body.source == DataSource.UPLOAD:
        raise HTTPException(409, "Uploaded data is compared in the Observatory, not streamed.")
    if body.source != rt.source:
        await rt.collector.stop()
        try:
            await asyncio.to_thread(rt.switch_source_sync, body.source, fallback=body.fallback)
        finally:
            if rt.settings.collector_enabled and rt.adapter is not None:
                rt.collector.start()
    return rt.sources_status()


def _require_injectable(rt: Runtime, what: str) -> None:
    if rt.simulator is None and rt.source != DataSource.OPEN5GS_LIVE:
        raise HTTPException(
            409, f"{what} is only available on the simulation or the live lab source."
        )


def _require_lab_header(request: Request) -> None:
    """Anything that acts on the real lab needs a custom header, so a web page cannot (CSRF)."""
    if not request.headers.get("x-nexus-lab"):
        raise HTTPException(403, "Requests that act on the lab need the X-Nexus-Lab header.")


@router.get("/lab/status", response_model=LabStatus, tags=["lab"])
def lab_status(request: Request) -> LabStatus:
    """Services, registration and PDU sessions read from the lab, plus the last script run."""
    rt = rt_of(request)
    job = rt.lab_control.job()
    try:
        body = rt.lab_agent.status()
        return LabStatus(
            up=True,
            generated_at=utcnow(),
            host=body.get("host"),
            services=body["services"],
            slices=body["slices"],
            job=job,
        )
    except (LabUnavailable, KeyError, ValueError) as exc:
        return LabStatus(up=False, generated_at=utcnow(), detail=str(exc), job=job)


@router.post("/lab/{action}", response_model=LabJob, tags=["lab"])
def lab_action(request: Request, action: LabAction) -> LabJob:
    """Run one of the three fixed lab scripts (start, stop, check)."""
    _require_lab_header(request)
    try:
        return rt_of(request).lab_control.start(action)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/faults/plan", response_model=FaultPlan, tags=["lab"])
def fault_plan(request: Request, body: InjectRequest) -> FaultPlan:
    """What injecting this would run on the active source. Changes nothing."""
    rt = rt_of(request)
    if body.node_id not in {n.id for n in rt.topology.nodes}:
        raise HTTPException(422, f"Unknown node {body.node_id!r}; pick a node from /api/topology.")
    return rt.fault_plan(body)


@router.get("/lab/real-vs-injected", response_model=RealVsInjected, tags=["lab"])
def real_vs_injected(request: Request) -> RealVsInjected:
    return rt_of(request).real_vs_injected()


@router.get("/sources/health", response_model=list[SourceHealthRow], tags=["sources"])
def sources_health(request: Request) -> list[SourceHealthRow]:
    return rt_of(request).source_health()


@router.post("/sim/inject", response_model=InjectResponse, tags=["simulation"])
async def sim_inject(request: Request, body: InjectRequest) -> InjectResponse:
    """Inject into the active source: the simulator, or a real fault in the running lab."""
    rt = rt_of(request)
    _require_injectable(rt, "Fault injection")
    if body.node_id not in {n.id for n in rt.topology.nodes}:
        raise HTTPException(422, f"Unknown node {body.node_id!r}; pick a node from /api/topology.")
    if rt.source == DataSource.OPEN5GS_LIVE:
        _require_lab_header(request)
    try:
        gt = await rt.inject(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LabUnavailable as exc:
        raise HTTPException(503, f"The lab did not accept the fault: {exc}") from exc
    return InjectResponse(ground_truth=gt)


@router.post("/sim/clear", response_model=ClearResponse, tags=["simulation"])
async def sim_clear(request: Request) -> ClearResponse:
    rt = rt_of(request)
    _require_injectable(rt, "Clearing faults")
    if rt.source == DataSource.OPEN5GS_LIVE:
        _require_lab_header(request)
    try:
        return ClearResponse(cleared=await rt.clear())
    except LabUnavailable as exc:
        raise HTTPException(503, f"The lab did not clear its faults: {exc}") from exc


@router.post("/sim/step", response_model=StepResponse, tags=["simulation"])
async def sim_step(request: Request, body: StepRequest | None = None) -> StepResponse:
    """Advance the simulation now instead of waiting for the collector (demos and tests)."""
    rt = rt_of(request)
    if rt.simulator is None:
        raise HTTPException(409, "Stepping is only available when the data source is simulation.")
    for _ in range((body or StepRequest()).steps):
        await rt.collector.tick_once()
    return StepResponse(steps=(body or StepRequest()).steps, latest_timestamp=rt.latest_timestamp)


async def ws_endpoint(ws: WebSocket) -> None:
    rt: Runtime = ws.app.state.runtime
    await ws.accept()
    rt.hub.add(ws)
    try:
        await ws.send_json(
            HelloMessage(
                seq=rt.seq,
                latest_timestamp=rt.latest_timestamp,
                source=rt.source,
                source_label=rt.source_label,
            ).model_dump(mode="json")
        )
        while True:
            text = await ws.receive_text()
            if text == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        rt.hub.remove(ws)
