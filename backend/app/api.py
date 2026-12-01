"""HTTP and WebSocket routes (T12, T38)."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from . import storage
from .config_loader import Topology
from .runtime import SOURCE_LABELS, Runtime
from .schemas.api import HelloMessage, SimInfo, StateResponse, TelemetryResponse
from .schemas.common import NODE_ID_RE, utcnow
from .schemas.simulation import (
    ClearResponse,
    InjectRequest,
    InjectResponse,
    StepRequest,
    StepResponse,
)
from .schemas.source import SourceStatus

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
    if rt.simulator is not None:
        sim = SimInfo(
            seed=rt.simulator.seed,
            interval_s=rt.interval_s,
            speed=rt.speed,
            running=rt.collector.running,
            tick=rt.simulator.tick,
        )
    return StateResponse(
        server_time=utcnow(),
        source=rt.source,
        source_label=SOURCE_LABELS[rt.source],
        fallback_active=False,
        seq=rt.seq,
        latest_timestamp=frames[-1].timestamp if frames else rt.latest_timestamp,
        frames=frames,
        active_faults=rt.active_faults(),
        sim=sim,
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
            s, node=node, slice_id=slice, since=since, until=until, limit=limit
        )
    return TelemetryResponse(frames=frames, limit=limit, truncated=truncated)


@router.get("/topology", response_model=Topology, tags=["topology"])
def get_topology(request: Request) -> Topology:
    return rt_of(request).topology


@router.get("/sources/status", response_model=list[SourceStatus], tags=["sources"])
def get_sources_status(request: Request) -> list[SourceStatus]:
    return rt_of(request).sources_status()


@router.post("/sim/inject", response_model=InjectResponse, tags=["simulation"])
async def sim_inject(request: Request, body: InjectRequest) -> InjectResponse:
    rt = rt_of(request)
    if rt.simulator is None:
        raise HTTPException(
            409, "Fault injection is only available when the data source is simulation."
        )
    if body.node_id not in {n.id for n in rt.topology.nodes}:
        raise HTTPException(422, f"Unknown node {body.node_id!r}; pick a node from /api/topology.")
    gt = await rt.inject(body)
    return InjectResponse(ground_truth=gt)


@router.post("/sim/clear", response_model=ClearResponse, tags=["simulation"])
async def sim_clear(request: Request) -> ClearResponse:
    rt = rt_of(request)
    if rt.simulator is None:
        raise HTTPException(
            409, "Clearing faults is only available when the data source is simulation."
        )
    return ClearResponse(cleared=await rt.clear())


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
                source_label=SOURCE_LABELS[rt.source],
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
