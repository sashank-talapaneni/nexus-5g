"""Wires the simulator, storage, ingestion, collector and WebSocket hub together."""

import asyncio
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from . import storage
from .config_loader import load_topology
from .db import make_engine
from .ingest import IngestionService, SimulationAdapter
from .schemas.api import EventMessage, FramesMessage
from .schemas.common import utcnow
from .schemas.enums import DataSource, SourceHealth
from .schemas.simulation import GroundTruth, InjectRequest
from .schemas.source import SourceStatus
from .settings import REPO_ROOT, Settings
from .sim import Simulator
from .ws import Hub

log = logging.getLogger("nexus.runtime")

BACKEND = REPO_ROOT / "backend"
SOURCE_LABELS = {
    DataSource.SIMULATION: "Simulation data",
    DataSource.OPEN5GS_LIVE: "Open5GS live",
    DataSource.OPEN5GS_RECORDED: "Open5GS recorded session",
    DataSource.UPLOAD: "Uploaded data",
}


def migrate(url: str) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def _floor(ts: datetime, interval_s: float) -> datetime:
    epoch = ts.timestamp()
    return datetime.fromtimestamp(epoch - epoch % interval_s, UTC)


class Runtime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        migrate(settings.database_url)
        self.engine: Engine = make_engine(settings.database_url)
        self.session_factory: sessionmaker[Session] = sessionmaker(
            self.engine, expire_on_commit=False
        )
        self.topology = load_topology(settings.config_dir)
        self.source = DataSource(settings.data_source)
        self.hub = Hub()
        self.lock = threading.Lock()  # guards the simulator across API and collector threads
        self.seq = 0
        self.latest_timestamp: datetime | None = None
        self.last_tick_wall: float | None = None
        self.speed = settings.collector_speed
        self.interval_s = settings.collector_interval_s

        with self.session_factory() as s:
            storage.save_topology(s, self.topology, utcnow())
            stored_latest = storage.latest_timestamp(s, self.source.value)
        start = _floor(utcnow(), self.interval_s)
        if stored_latest is not None and stored_latest >= start:
            start = stored_latest + timedelta(seconds=self.interval_s)

        self.simulator: Simulator | None = None
        self.adapter: SimulationAdapter | None = None
        if self.source == DataSource.SIMULATION:
            self.simulator = Simulator(
                self.topology, seed=settings.sim_seed, interval_s=self.interval_s, start=start
            )
            self.adapter = SimulationAdapter(self.simulator)
        self.ingestion = IngestionService(
            self.session_factory, self.topology, source=self.source.value
        )
        from .collector import Collector  # noqa: PLC0415  (avoids an import cycle)

        self.collector = Collector(self)

    # ---- simulation control (sync; callers use asyncio.to_thread) ---------------------------
    def require_simulation(self) -> Simulator:
        if self.simulator is None:
            raise PermissionError("fault injection is only available in simulation mode")
        return self.simulator

    def inject_sync(self, req: InjectRequest) -> GroundTruth:
        sim = self.require_simulation()
        with self.lock:
            gt = sim.inject(
                req.fault_type,
                req.node_id,
                req.severity,
                req.duration_s,
                downstream_gain=req.downstream_gain,
            )
        with self.session_factory() as s:
            storage.save_ground_truth(s, gt)
        return gt

    def clear_sync(self) -> list[GroundTruth]:
        sim = self.require_simulation()
        with self.lock:
            cleared = sim.clear()
        with self.session_factory() as s:
            for gt in cleared:
                storage.mark_ground_truth_cleared(s, gt)
        return cleared

    def active_faults(self) -> list[GroundTruth]:
        if self.simulator is None:
            return []
        with self.lock:
            return self.simulator.active_faults()

    # ---- async helpers ----------------------------------------------------------------------
    async def inject(self, req: InjectRequest) -> GroundTruth:
        gt = await asyncio.to_thread(self.inject_sync, req)
        await self.hub.broadcast(
            EventMessage(event="fault_injected", timestamp=utcnow(), ground_truth=gt)
        )
        return gt

    async def clear(self) -> int:
        cleared = await asyncio.to_thread(self.clear_sync)
        await self.hub.broadcast(
            EventMessage(event="faults_cleared", timestamp=utcnow(), cleared=len(cleared))
        )
        return len(cleared)

    async def publish(self, frames: list) -> None:
        self.seq += 1
        self.latest_timestamp = frames[0].timestamp
        await self.hub.broadcast(
            FramesMessage(seq=self.seq, timestamp=frames[0].timestamp, frames=frames)
        )

    # ---- status -----------------------------------------------------------------------------
    def sources_status(self) -> list[SourceStatus]:
        out = []
        for src in DataSource:
            active = src == self.source
            if not active:
                out.append(
                    SourceStatus(
                        source=src,
                        label=SOURCE_LABELS[src],
                        health=SourceHealth.NOT_CONFIGURED,
                        active=False,
                        detail="Not configured in this build" if src != DataSource.UPLOAD else None,
                    )
                )
                continue
            period = self.interval_s / max(self.speed, 1e-6)
            fresh = (
                self.last_tick_wall is not None
                and time.monotonic() - self.last_tick_wall < max(10.0, 3 * period)
            )
            if self.latest_timestamp is None:
                health, detail = SourceHealth.DEGRADED, "No frames received yet"
            elif fresh or not self.collector.running:
                health = SourceHealth.OK
                detail = (
                    "Streaming"
                    if self.collector.running
                    else "Collector paused; frames advance on request"
                )
            else:
                health, detail = SourceHealth.DEGRADED, "No new frames recently"
            out.append(
                SourceStatus(
                    source=src,
                    label=SOURCE_LABELS[src],
                    health=health,
                    active=True,
                    last_frame_at=self.latest_timestamp,
                    detail=detail,
                    fallback_active=False,
                )
            )
        return out

    def close(self) -> None:
        self.engine.dispose()


def default_db_path() -> Path:
    return BACKEND / "nexus.sqlite"
