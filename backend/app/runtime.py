"""Wires the simulator, storage, ingestion, collector and WebSocket hub together."""

import asyncio
import json
import logging
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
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
from .diagnosis.graphrag import (
    GraphRetriever,
    build_graph,
    load_lab_incidents,
    read_graph,
    save_graph,
)
from .diagnosis.kb import KnowledgeBase, load_kb
from .diagnosis.llm import LlmManager
from .diagnosis.orchestrator import IncidentOrchestrator, Outcome, Prepared
from .diagnosis.providers import OfflineProvider
from .diagnosis.safety import SafetyGate
from .ingest import IngestionService, SimulationAdapter, SourceAdapter
from .ingest.open5gs import PrometheusAdapter, PrometheusClient, RecordedSessionAdapter
from .lab.client import LabAgent, ground_truth_from
from .lab.control import LabControl
from .lab.plan import describe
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
from .schemas.enums import DataSource, DiagnosisProvider, IncidentStatus, SourceHealth
from .schemas.lab import FaultPlan, RealVsInjected, SourceHealthRow
from .schemas.simulation import GroundTruth, InjectRequest
from .schemas.source import SourceStatus
from .settings import REPO_ROOT, Settings
from .sim import Simulator
from .topology.graph import DependencyGraph, PropertyGraph
from .ws import Hub

log = logging.getLogger("nexus.runtime")

BACKEND = REPO_ROOT / "backend"
DOWN_AFTER = 3  # consecutive failed polls before a live source is reported down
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


def _uncalibrated_here(status: ModelStatus) -> ModelStatus:
    """The simulator's model scoring lab data: its interval was not calibrated on this source."""
    calibration = CalibrationState(status.calibration.cal)
    calibration.stale_reason = "Calibrated on simulator data, not on lab data"
    return ModelStatus(status.loaded, calibration, status.reason)


class Runtime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        migrate(settings.database_url)
        self.db_engine: Engine = make_engine(settings.database_url)
        self.session_factory: sessionmaker[Session] = sessionmaker(
            self.db_engine, expire_on_commit=False
        )
        self.topology = load_topology(settings.config_dir)
        self.source = DataSource(settings.data_source)
        self.fallback_from: DataSource | None = None  # set when simulation replaced a dead source
        self.hub = Hub()
        self.lock = threading.Lock()  # guards the simulator across API and collector threads
        self.seq = 0
        self.latest_timestamp: datetime | None = None
        self.last_tick_wall: float | None = None
        self.interval_s = settings.collector_interval_s

        self.scoring = load_scoring(settings.config_dir)
        self.graph = DependencyGraph(self.topology)
        with self.session_factory() as s:
            storage.save_topology(s, self.topology, utcnow())
            PropertyGraph(s).load(self.topology)
            # the incident knowledge graph (T84): rebuilt from config, stored, then read back
            save_graph(
                s,
                build_graph(
                    load_kb(settings.config_dir / "incidents.json"),
                    load_lab_incidents(settings.config_dir / "lab_incidents.json"),
                    self.topology,
                ),
            )
            self.retriever = GraphRetriever(read_graph(s))
            decision_n, event_n = storage.max_audit_numbers(s)
        if settings.scorer == "heuristic":
            self.sim_model_status = ModelStatus(
                None, CalibrationState(None), "Heuristic selected by configuration (SCORER)"
            )
        else:
            self.sim_model_status = load_model_status(settings.model_dir)
        # a model fine-tuned on the lab train split, used for the lab sources when it exists
        self.lab_model_status: ModelStatus | None = None
        if settings.scorer != "heuristic" and (settings.lab_model_dir / "model.pt").is_file():
            status = load_model_status(settings.lab_model_dir)
            # "use_live" is set by scripts/train_lab.py from the val split, never from test
            use = status.loaded is not None and status.loaded.metadata.get("use_live", True)
            self.lab_model_status = status if use else None
        self.lab_agent = LabAgent(settings.lab_agent_url)
        self.lab_control = LabControl()
        self.lab_truths: list[GroundTruth] = []  # real faults injected from this app
        self.lab_alert_at: dict[str, datetime] = {}  # scenario id -> first alert (wall clock)
        self.lab_audit_at: dict[str, datetime] = {}
        self.lab_incident: dict[str, str] = {}
        self.tick_times: deque[float] = deque(maxlen=600)  # monotonic time of accepted ticks
        self.catalogue = ActionCatalogue(load_effects(settings.config_dir), self.graph)
        self.offline = OfflineProvider(self.catalogue)
        self.llm = LlmManager(settings, self.offline)
        self._build_pipeline(self.source)
        self.orchestrator = IncidentOrchestrator(
            engine=self.engine,
            kb=KnowledgeBase(),
            provider=self.llm.provider(),  # T19: offline unless a hosted provider is enabled
            offline=self.offline,
            catalogue=self.catalogue,
            gate=SafetyGate(load_safety(settings.config_dir), self.catalogue),
            diagnose_after_s=settings.diagnose_after_s,
            provisional_after_s=settings.provisional_after_s,
            start_decision=decision_n + 1,
            start_event=event_n + 1,
            causal=self.intelligence.causal,
            retriever=self.retriever,
        )
        # a model answers on its own thread so detection never waits for it (T86)
        self.reasoner_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reasoner")
        self.pending: set[Future] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._warm_up()
        from .collector import Collector  # noqa: PLC0415  (avoids an import cycle)

        self.collector = Collector(self)
        self._bootstrap_detection()

    def _build_pipeline(self, source: DataSource) -> None:
        """Detection engine, adapter and ingestion for one data source (also used to switch)."""
        settings = self.settings
        self.source = source
        self.speed = settings.collector_speed if source != DataSource.OPEN5GS_LIVE else 1.0
        self.latest_timestamp = None
        self.last_tick_wall = None
        lab_source = source in (DataSource.OPEN5GS_LIVE, DataSource.OPEN5GS_RECORDED)
        if not lab_source:
            self.model_status = self.sim_model_status
        elif self.lab_model_status:
            self.model_status = self.lab_model_status
        else:
            self.model_status = _uncalibrated_here(self.sim_model_status)
        self.tick_times.clear()
        with self.session_factory() as s:
            stored_latest = storage.latest_timestamp(s, source.value)
            alert_n, incident_n = storage.max_numbers(s)
        self.engine = DetectionEngine(
            self.graph,
            self.scoring,
            source=source,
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
            data_set="lab" if lab_source else "simulation",
        )
        now_floor = _floor(utcnow(), self.interval_s)
        start = now_floor
        self.preroll = 0
        if stored_latest is not None and stored_latest >= now_floor:
            start = stored_latest + timedelta(seconds=self.interval_s)
        elif source == DataSource.SIMULATION and settings.preroll_ticks > 0:
            # quiet simulated history just before "now", so scores exist from the first second
            start = now_floor - timedelta(seconds=settings.preroll_ticks * self.interval_s)
            if stored_latest is not None and start <= stored_latest:
                start = stored_latest + timedelta(seconds=self.interval_s)
            self.preroll = max(0, round((now_floor - start).total_seconds() / self.interval_s))

        self.simulator: Simulator | None = None
        self.adapter: SourceAdapter | None = None
        if source == DataSource.SIMULATION:
            self.simulator = Simulator(
                self.topology, seed=settings.sim_seed, interval_s=self.interval_s, start=start
            )
            self.adapter = SimulationAdapter(self.simulator)
        elif source == DataSource.OPEN5GS_LIVE:
            self.adapter = PrometheusAdapter(
                PrometheusClient(settings.prometheus_url), interval_s=self.interval_s
            )
        elif source == DataSource.OPEN5GS_RECORDED:
            self.adapter = RecordedSessionAdapter(
                settings.session_path, start=start, interval_s=self.interval_s
            )
        self.ingestion = IngestionService(self.session_factory, self.topology, source=source.value)

    def switch_source_sync(self, target: DataSource, *, fallback: bool = False) -> None:
        """Change the active source. The collector must be stopped by the caller.

        Live incidents of the old source are resolved by the bootstrap (T41); stored frames of
        every source stay in the database, labelled with the source they came from.
        """
        if target == DataSource.UPLOAD:
            raise ValueError("uploaded data is compared in the Observatory, not streamed")
        with self.lock:
            previous = self.source
            self._build_pipeline(target)
            self.orchestrator.engine = self.engine
            self.orchestrator.causal = self.intelligence.causal
            self.fallback_from = previous if fallback and target == DataSource.SIMULATION else None
            self.seq = 0
        self._bootstrap_detection()  # takes the lock itself while it polls the simulator

    @property
    def source_label(self) -> str:
        if self.source == DataSource.OPEN5GS_RECORDED and isinstance(
            self.adapter, RecordedSessionAdapter
        ):
            return self.adapter.label
        return SOURCE_LABELS[self.source]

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
            if self.orchestrator.provisional_due(inc, result.timestamp):
                early = self.orchestrator.run_provisional(inc)  # offline rules: milliseconds
                if early is not None:
                    with self.session_factory() as s:
                        storage.save_audit(s, inc, early.decision, early.events)
                    self._note_lab_audit(inc.id)
                    result.incident_events.append(IncidentEvent("updated", inc))
            if self.orchestrator.due(inc, result.timestamp):
                if self.orchestrator.provider.kind == DiagnosisProvider.LLM:
                    self._diagnose_later(inc)
                else:
                    outcomes.append(self._orchestrate(inc))
                    self._note_lab_audit(inc.id)
                result.incident_events.append(IncidentEvent("updated", inc))
        return outcomes

    def _diagnose_later(self, inc) -> None:
        """Read the context now, ask the model off the lock, gate and audit when it answers."""
        prepared = self.orchestrator.prepare(inc)
        inc.status = IncidentStatus.DIAGNOSING
        future = self.reasoner_pool.submit(self._reason_and_complete, inc, prepared, self.engine)
        self.pending.add(future)
        future.add_done_callback(self.pending.discard)

    def _reason_and_complete(self, inc, prepared: Prepared, engine) -> None:
        try:
            diagnosis = self.orchestrator.reason(prepared)
            with self.lock:
                if engine is not self.engine or engine.incidents.incidents.get(inc.id) is not inc:
                    return  # the data source changed while the model was thinking
                if inc.status != IncidentStatus.DIAGNOSING:
                    log.info("%s ended before its diagnosis arrived; discarded", inc.id)
                    return
                self._complete(inc, prepared, diagnosis)
                self._note_lab_audit(inc.id)
                with self.session_factory() as s:
                    storage.save_incident(s, inc)
            if self.loop is not None and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.hub.broadcast(IncidentMessage(event="updated", incident=inc)), self.loop
                )
        except Exception:  # noqa: BLE001
            log.exception("diagnosis of %s failed", inc.id)

    def wait_for_diagnoses(self, timeout: float | None = None) -> None:
        """Block until every diagnosis in flight is recorded (tests and scripts)."""
        wait(list(self.pending), timeout=timeout)

    def _complete(self, inc, prepared: Prepared, diagnosis) -> Outcome:
        outcome = self.orchestrator.complete(inc, prepared, diagnosis)
        with self.session_factory() as s:
            storage.save_audit(s, inc, outcome.decision, outcome.events)
        return outcome

    def _orchestrate(self, inc) -> Outcome:
        outcome = self.orchestrator.run(inc)
        with self.session_factory() as s:
            storage.save_audit(s, inc, outcome.decision, outcome.events)
        return outcome

    def diagnose_now(self, incident_id: str) -> Outcome | None:
        """Run the pipeline again for a live incident (operator request). Appends a new decision."""
        with self.lock:
            inc = self.engine.incidents.incidents.get(incident_id)
            if inc is None:
                return None
            prepared = self.orchestrator.prepare(inc)
        diagnosis = self.orchestrator.reason(prepared)  # may be slow: the lock is not held
        with self.lock:
            return self._complete(inc, prepared, diagnosis)

    def persist_detection(self, result: TickResult) -> None:
        with self.session_factory() as s:
            for inc in result.live_incidents:
                storage.save_incident(s, inc)
            for ev in result.incident_events:
                storage.save_incident(s, ev.incident)

    async def detect(self, frames: list) -> TickResult:
        """Score a tick, persist alerts and incidents, and broadcast what changed."""
        self.loop = asyncio.get_running_loop()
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
            self._note_lab_alert(result)
            self.persist_detection(result)
            self.diagnose_due(result)  # persists its own audit records; adds "updated" events
        return result

    # ---- simulation control (sync; callers use asyncio.to_thread) ---------------------------
    def require_simulation(self) -> Simulator:
        if self.simulator is None:
            raise PermissionError("fault injection is only available in simulation mode")
        return self.simulator

    def inject_sync(self, req: InjectRequest) -> GroundTruth:
        if self.source == DataSource.OPEN5GS_LIVE:
            return self._inject_lab(req)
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
        if self.source == DataSource.OPEN5GS_LIVE:
            return self._clear_lab()
        sim = self.require_simulation()
        with self.lock:
            cleared = sim.clear()
        with self.session_factory() as s:
            for gt in cleared:
                storage.mark_ground_truth_cleared(s, gt)
        return cleared

    def active_faults(self) -> list[GroundTruth]:
        if self.source == DataSource.OPEN5GS_LIVE:
            now = utcnow()
            return [t for t in self.lab_truths if t.cleared_at is None and t.ends_at > now]
        # checked under the lock: a source switch replaces the simulator while it holds it
        with self.lock:
            return [] if self.simulator is None else self.simulator.active_faults()

    # ---- real lab faults (the lab agent runs them; the app only records the ground truth) ------
    def _inject_lab(self, req: InjectRequest) -> GroundTruth:
        if req.downstream_gain != 1.0:
            raise ValueError("downstream_gain exists only in the simulator")
        injected_at = utcnow()
        record = self.lab_agent.inject(req)  # validated again inside the lab
        gt = ground_truth_from(
            record, self.topology, injected_at=injected_at, interval_s=self.interval_s
        )
        with self.session_factory() as s:
            gt = storage.save_ground_truth(s, gt)
        self.lab_truths.append(gt)
        return gt

    def _clear_lab(self) -> list[GroundTruth]:
        running = self.active_faults()
        self.lab_agent.clear()
        now = utcnow()
        for gt in running:
            gt.cleared_at = now
            with self.session_factory() as s:
                storage.mark_ground_truth_cleared(s, gt)
        return running

    def _note_lab_alert(self, result: TickResult) -> None:
        if self.source != DataSource.OPEN5GS_LIVE or not self.lab_truths:
            return
        gt = self.lab_truths[-1]
        if gt.scenario_id in self.lab_alert_at:
            return
        affected = {a.node_id for a in gt.affected_nodes}
        for ev in result.alert_events:
            if ev.kind == "raised" and ev.alert.node_id in affected:
                self.lab_alert_at[gt.scenario_id] = utcnow()
        if gt.scenario_id in self.lab_alert_at:
            live = self.engine.incidents.live()
            if live:
                self.lab_incident[gt.scenario_id] = live[-1].id

    def _note_lab_audit(self, incident_id: str) -> None:
        if self.source != DataSource.OPEN5GS_LIVE or not self.lab_truths:
            return
        key = self.lab_truths[-1].scenario_id
        if self.lab_incident.get(key) == incident_id:
            self.lab_audit_at.setdefault(key, utcnow())

    def fault_plan(self, req: InjectRequest) -> FaultPlan:
        if self.source == DataSource.OPEN5GS_LIVE:
            return FaultPlan(
                source=self.source,
                acting_on="Open5GS live lab",
                real=True,
                description=describe(req.fault_type.value, req.node_id, req.severity),
            )
        if self.source == DataSource.SIMULATION:
            return FaultPlan(
                source=self.source,
                acting_on="Simulation",
                real=False,
                description=f"Simulated {req.fault_type.value} generator on {req.node_id}, "
                f"severity {req.severity:g}, for {req.duration_s:g} s",
            )
        return FaultPlan(
            source=self.source,
            acting_on=self.source_label,
            real=False,
            description="Nothing: a recorded session is replayed as it was captured.",
        )

    def real_vs_injected(self) -> RealVsInjected:
        base = {"source": self.source, "source_label": self.source_label}
        if self.source != DataSource.OPEN5GS_LIVE or not self.lab_truths:
            return RealVsInjected(available=False, **base)
        gt = self.lab_truths[-1]
        inc_id = self.lab_incident.get(gt.scenario_id)
        ranked = rank = None
        with self.lock:
            inc = self.engine.incidents.incidents.get(inc_id) if inc_id else None
            if inc and inc.localisation:
                ranked = inc.localisation.top
                rank = next(
                    (c.rank for c in inc.localisation.ranked if c.node_id == gt.node_id), None
                )
        alert_at = self.lab_alert_at.get(gt.scenario_id)
        audit_at = self.lab_audit_at.get(gt.scenario_id)
        return RealVsInjected(
            available=True,
            ground_truth=gt,
            active=gt in self.active_faults(),
            incident_id=inc_id,
            ranked_source=ranked,
            injected_rank=rank,
            fault_to_alert_s=round((alert_at - gt.injected_at).total_seconds(), 1)
            if alert_at
            else None,
            alert_to_audit_s=round((audit_at - alert_at).total_seconds(), 1)
            if alert_at and audit_at
            else None,
            **base,
        )

    def source_health(self) -> list[SourceHealthRow]:
        """Ticks accepted in the last minute (active source) and stored rejects per source."""
        cutoff = time.monotonic() - 60
        recent = sum(1 for t in self.tick_times if t >= cutoff)
        with self.session_factory() as s:
            rejected = storage.reject_counts(s)
        rows = [DataSource.OPEN5GS_LIVE, DataSource.SIMULATION, DataSource.UPLOAD]
        if self.source == DataSource.OPEN5GS_RECORDED:
            rows.insert(0, DataSource.OPEN5GS_RECORDED)
        return [
            SourceHealthRow(
                source=src,
                label=SOURCE_LABELS[src],
                frames_per_min=recent if src == self.source else 0,
                rejected=rejected.get(src.value, 0),
            )
            for src in rows
        ]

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
        self._warm_up()

    def llm_setting(self):
        """The reasoner setting; in automatic mode Ollama is picked up once it is reachable."""
        if self.llm.refresh():
            with self.lock:
                self.orchestrator.provider = self.llm.provider()
            self._warm_up()
        return self.llm.setting()

    def _warm_up(self) -> None:
        if self.llm.selected == "ollama" and self.llm._post is None:
            provider = self.llm.provider()
            threading.Thread(target=provider.warm_up, name="ollama-warm-up", daemon=True).start()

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
    def _session_info(self):
        from .ingest.open5gs import read_session  # noqa: PLC0415

        if isinstance(self.adapter, RecordedSessionAdapter):
            return self.adapter.info
        return read_session(self.settings.session_path)[0]

    def _recorded_status(self, active: bool) -> SourceStatus:
        info = self._session_info()
        label = SOURCE_LABELS[DataSource.OPEN5GS_RECORDED]
        if info.placeholder:
            label += " (placeholder)"
        if info.error:
            return SourceStatus(
                source=DataSource.OPEN5GS_RECORDED,
                label=label,
                health=SourceHealth.DOWN if active else SourceHealth.NOT_CONFIGURED,
                active=active,
                detail=f"{info.error}. Create one with scripts/lab/capture.ps1 -Fixture "
                "(docs/LAB_SETUP.md).",
                offer_fallback=active,
            )
        kind = (
            "PLACEHOLDER fixture: generated in the real format, not captured from Open5GS"
            if info.placeholder
            else f"Real capture, {info.captured_at or 'time unknown'}"
        )
        detail = f"{kind}. {info.samples} samples at {info.interval_s:g} s, replayed in a loop. "
        detail += "Recorded, never live."
        sessions = self._lab_sessions()
        if sessions and not info.placeholder:
            detail = f"{sessions} labelled lab sessions in data/lab. {detail}"
        return SourceStatus(
            source=DataSource.OPEN5GS_RECORDED,
            label=label,
            health=SourceHealth.OK,
            active=active,
            last_frame_at=self.latest_timestamp if active else None,
            detail=detail,
            placeholder=info.placeholder,
            selectable=not active,
        )

    def _live_status(self, active: bool) -> SourceStatus:
        label = SOURCE_LABELS[DataSource.OPEN5GS_LIVE]
        url = self.settings.prometheus_url
        if not active:
            return SourceStatus(
                source=DataSource.OPEN5GS_LIVE,
                label=label,
                health=SourceHealth.NOT_CONFIGURED,
                active=False,
                detail=f"Reads Prometheus at {url}. Select it to try; if the lab is not running "
                "the app says so and offers simulation instead (docs/LAB_SETUP.md).",
                selectable=True,
            )
        h = self.adapter.health if isinstance(self.adapter, PrometheusAdapter) else None
        if h is None or h.consecutive_failures >= DOWN_AFTER:
            err = h.last_error if h and h.last_error else "no answer"
            return SourceStatus(
                source=DataSource.OPEN5GS_LIVE,
                label=f"{label}: disconnected",
                health=SourceHealth.DOWN,
                active=True,
                last_frame_at=self.latest_timestamp,
                detail=f"Prometheus at {url} is unreachable ({err}). No frames are being stored "
                "and nothing is substituted. Switch to simulation to keep the demo running; "
                "it will be labelled as not live.",
                offer_fallback=True,
            )
        if h.consecutive_failures > 0:
            return SourceStatus(
                source=DataSource.OPEN5GS_LIVE,
                label=label,
                health=SourceHealth.DEGRADED,
                active=True,
                last_frame_at=self.latest_timestamp,
                detail=f"Last poll failed ({h.last_error}); retrying.",
            )
        if h.last_success_at is None:
            return SourceStatus(
                source=DataSource.OPEN5GS_LIVE,
                label=label,
                health=SourceHealth.DEGRADED,
                active=True,
                detail="Waiting for the first Prometheus answer",
            )
        ctx = h.context

        def fmt(v: float | None) -> str:
            return "n/a" if v is None else f"{v:g}"

        age = max(0, round((utcnow() - h.last_success_at).total_seconds()))
        detail = (
            f"Prometheus {url.split('//')[-1]} · {fmt(ctx.get('targets_up'))} targets up · last "
            f"scrape {age} s ago. Registered UEs {fmt(ctx.get('amf_registered_ues'))}, "
            f"PDU sessions {fmt(ctx.get('smf_pdu_sessions'))}, UPF sessions "
            f"{fmt(ctx.get('upf_sessions'))}. {h.metrics_available} canonical values this tick."
        )
        health = SourceHealth.OK if h.metrics_available else SourceHealth.DEGRADED
        if not h.metrics_available:
            detail += " Prometheus answered but none of the mapped metrics exist yet."
        return SourceStatus(
            source=DataSource.OPEN5GS_LIVE,
            label=label,
            health=health,
            active=True,
            last_frame_at=self.latest_timestamp,
            detail=detail,
        )

    def _lab_sessions(self) -> int:
        """Recorded labelled sessions that exist on disk (data/lab/manifest.json)."""
        root = self.settings.lab_data_dir
        try:
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            return sum((root / s["file"]).is_file() for s in manifest["sessions"])
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def sources_status(self) -> list[SourceStatus]:
        out = []
        for src in DataSource:
            active = src == self.source
            if src == DataSource.UPLOAD and not active:
                out.append(self._upload_status())
                continue
            if src == DataSource.OPEN5GS_LIVE:
                out.append(self._live_status(active))
                continue
            if src == DataSource.OPEN5GS_RECORDED:
                out.append(self._recorded_status(active))
                continue
            if not active:
                out.append(
                    SourceStatus(
                        source=src,
                        label=SOURCE_LABELS[src],
                        health=SourceHealth.OK,
                        active=False,
                        detail="Deterministic simulator. Never labelled as live 5G telemetry.",
                        selectable=src == DataSource.SIMULATION,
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
            fallback = self.fallback_from is not None
            if fallback:
                detail = (
                    f"Fallback: {SOURCE_LABELS[self.fallback_from]} was unavailable. "
                    f"This is simulated data, not live 5G telemetry. {detail}"
                )
            out.append(
                SourceStatus(
                    source=src,
                    label=SOURCE_LABELS[src],
                    health=health,
                    active=True,
                    last_frame_at=self.latest_timestamp,
                    detail=detail,
                    fallback_active=fallback,
                )
            )
        return out

    def close(self) -> None:
        self.reasoner_pool.shutdown(wait=False, cancel_futures=True)
        self.db_engine.dispose()


def default_db_path() -> Path:
    return BACKEND / "nexus.sqlite"
