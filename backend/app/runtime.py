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
from .config_loader import load_effects, load_safety, load_scoring, load_sla, load_topology
from .db import make_engine
from .detect.alerts import IncidentEvent
from .detect.engine import DetectionEngine, TickResult
from .diagnosis.actions import ActionCatalogue
from .diagnosis.kb import KnowledgeBase
from .diagnosis.llm import LlmManager
from .diagnosis.orchestrator import IncidentOrchestrator, Outcome
from .diagnosis.providers import OfflineProvider
from .diagnosis.safety import SafetyGate
from .ingest import IngestionService, SimulationAdapter
from .ml.calibration import CalibrationState
from .ml.scorer import GruScorer, ModelStatus, build_scorer, load_model_status
from .ml.service import IntelligenceService
from .schemas.api import (
    AlertMessage,
    EventMessage,
    FramesMessage,
    IncidentMessage,
    PredictionsMessage,
)
from .schemas.common import utcnow
from .schemas.enums import DataSource, IncidentStatus, SourceHealth
from .schemas.simulation import GroundTruth, InjectRequest
from .schemas.source import SourceStatus
from .settings import REPO_ROOT, Settings
from .sim import Simulator
from .topology.graph import DependencyGraph, PropertyGraph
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

        self.scoring = load_scoring(settings.config_dir)
        self.graph = DependencyGraph(self.topology)
        with self.session_factory() as s:
            storage.save_topology(s, self.topology, utcnow())
            PropertyGraph(s).load(self.topology)
            stored_latest = storage.latest_timestamp(s, self.source.value)
            alert_n, incident_n = storage.max_numbers(s)
            decision_n, event_n = storage.max_audit_numbers(s)
        if settings.scorer == "heuristic":
            self.model_status = ModelStatus(
                None, CalibrationState(None), "Heuristic selected by configuration (SCORER)"
            )
        else:
            self.model_status = load_model_status(settings.model_dir)
        self.engine = DetectionEngine(
            self.graph,
            self.scoring,
            source=self.source,
            interval_s=self.interval_s,
            scorer=build_scorer(self.model_status, self.scoring),
            start_alert_id=alert_n + 1,
            start_incident_number=incident_n + 1,
        )
        self.intelligence = IntelligenceService(
            self.model_status,
            self.engine.scorer if isinstance(self.engine.scorer, GruScorer) else None,
            self.scoring,
            load_sla(settings.config_dir),
        )
        self.catalogue = ActionCatalogue(load_effects(settings.config_dir), self.graph)
        self.offline = OfflineProvider(self.catalogue)
        self.llm = LlmManager(settings, self.offline)
        self.orchestrator = IncidentOrchestrator(
            engine=self.engine,
            kb=KnowledgeBase(),
            provider=self.llm.provider(),  # T19: offline unless a hosted provider is enabled
            offline=self.offline,
            catalogue=self.catalogue,
            gate=SafetyGate(load_safety(settings.config_dir), self.catalogue),
            diagnose_after_s=settings.diagnose_after_s,
            start_decision=decision_n + 1,
            start_event=event_n + 1,
        )
        now_floor = _floor(utcnow(), self.interval_s)
        start = now_floor
        self.preroll = 0
        if stored_latest is not None and stored_latest >= now_floor:
            start = stored_latest + timedelta(seconds=self.interval_s)
        elif self.source == DataSource.SIMULATION and settings.preroll_ticks > 0:
            # quiet simulated history just before "now", so scores exist from the first second
            start = now_floor - timedelta(seconds=settings.preroll_ticks * self.interval_s)
            if stored_latest is not None and start <= stored_latest:
                start = stored_latest + timedelta(seconds=self.interval_s)
            self.preroll = max(0, round((now_floor - start).total_seconds() / self.interval_s))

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
        self._bootstrap_detection()

    # ---- detection ----------------------------------------------------------------------------
    def _bootstrap_detection(self) -> None:
        """Warm the engine from stored frames and quiet pre-roll, then forget any alerts it raised.

        Alerts and incidents from before this run are not re-created; leftovers from a previous
        run are resolved (T41).
        """
        with self.session_factory() as s:
            frames = storage.recent_ticks(s, self.source.value, 80)
        by_ts: dict[datetime, list] = {}
        for f in frames:
            by_ts.setdefault(f.timestamp, []).append(f)
        for ts in sorted(by_ts):
            self.engine.process_tick(by_ts[ts])
        self.engine.finish_bootstrap()
        if self.simulator is not None:
            for _ in range(self.preroll):
                result = self.collector._poll_and_ingest()
                if result.accepted:
                    self.engine.process_tick(result.accepted)
                    self.latest_timestamp = result.accepted[0].timestamp
        self.engine.reset_alerting()
        with self.session_factory() as s:
            leftovers = storage.live_incidents(s)
            now = utcnow()
            for inc in leftovers:
                for a in inc.alerts:
                    if a.active:
                        a.active = False
                        a.cleared_at = now
                inc.status = IncidentStatus.RESOLVED
                inc.closed_at = inc.closed_at or now
                storage.save_incident(s, inc)

    def diagnose_due(self, result: TickResult) -> list[Outcome]:
        """Diagnose, gate, simulate and audit every incident whose localisation has settled."""
        outcomes = []
        for inc in self.engine.incidents.live():
            if self.orchestrator.due(inc, result.timestamp):
                outcomes.append(self._orchestrate(inc))
                result.incident_events.append(IncidentEvent("updated", inc))
        return outcomes

    def _orchestrate(self, inc) -> Outcome:
        outcome = self.orchestrator.run(inc)
        with self.session_factory() as s:
            storage.save_audit(s, inc, outcome.decision, outcome.events)
        return outcome

    def diagnose_now(self, incident_id: str) -> Outcome | None:
        """Run the pipeline again for a live incident (operator request). Appends a new decision."""
        with self.lock:
            inc = self.engine.incidents.incidents.get(incident_id)
            return None if inc is None else self._orchestrate(inc)

    def persist_detection(self, result: TickResult) -> None:
        with self.session_factory() as s:
            for inc in result.live_incidents:
                storage.save_incident(s, inc)
            for ev in result.incident_events:
                storage.save_incident(s, ev.incident)

    async def detect(self, frames: list) -> TickResult:
        """Score a tick, persist alerts and incidents, and broadcast what changed."""
        result = await asyncio.to_thread(self._detect_sync, frames)
        await self.hub.broadcast(
            PredictionsMessage(
                seq=self.seq,
                timestamp=result.timestamp,
                predictions=list(result.predictions.values()),
                scored_nodes=result.scored_nodes,
                total_nodes=result.total_nodes,
            )
        )
        for ev in result.alert_events:
            await self.hub.broadcast(AlertMessage(event=ev.kind, alert=ev.alert))
        for iev in result.incident_events:
            await self.hub.broadcast(IncidentMessage(event=iev.kind, incident=iev.incident))
        return result

    def _detect_sync(self, frames: list) -> TickResult:
        with self.lock:
            result = self.engine.process_tick(frames)
            self.persist_detection(result)
            self.diagnose_due(result)  # persists its own audit records; adds "updated" events
        return result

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

    def select_llm(self, name: str) -> None:
        """Switch the diagnosis provider (offline or an enabled hosted one)."""
        with self.lock:
            self.llm.select(name)
            self.orchestrator.provider = self.llm.provider()

    def _upload_status(self) -> SourceStatus:
        from .uploads import list_uploads  # noqa: PLC0415

        with self.session_factory() as s:
            ups = [u for u in list_uploads(s) if u.kind == "telemetry"]
        label = SOURCE_LABELS[DataSource.UPLOAD]
        if not ups:
            return SourceStatus(
                source=DataSource.UPLOAD,
                label=label,
                health=SourceHealth.NOT_CONFIGURED,
                active=False,
                detail="No file uploaded yet",
            )
        rows = sum(u.rows for u in ups)
        last = max((u.last_timestamp for u in ups if u.last_timestamp), default=None)
        plural = "s" if len(ups) != 1 else ""
        return SourceStatus(
            source=DataSource.UPLOAD,
            label=label,
            health=SourceHealth.OK,
            active=False,
            last_frame_at=last,
            detail=f"{len(ups)} file{plural}, {rows:,} frames stored; compared in the Observatory",
        )

    # ---- status -----------------------------------------------------------------------------
    def sources_status(self) -> list[SourceStatus]:
        out = []
        for src in DataSource:
            active = src == self.source
            if not active and src == DataSource.UPLOAD:
                out.append(self._upload_status())
                continue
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
