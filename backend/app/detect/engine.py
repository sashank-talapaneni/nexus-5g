"""DetectionEngine: frames in, predictions, alerts, incidents and localisation out.

Pure (no database, no network) so the live runtime and the evaluation scripts share one code path.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from ..config_loader import ScoringConfig
from ..schemas.alert import Alert
from ..schemas.api import EngineInfo
from ..schemas.common import utcnow
from ..schemas.diagnosis import MetricChange
from ..schemas.enums import DataSource, RiskClass
from ..schemas.graph import GraphContext, GraphNeighbour
from ..schemas.incident import Incident
from ..schemas.prediction import Prediction
from ..schemas.telemetry import TelemetryFrame
from ..topology.graph import DependencyGraph, classify_relationship
from .alerts import AlertEngine, AlertEvent, IncidentEvent, IncidentManager, risk_class
from .localise import Episode, Obs, localise, update_episode
from .scoring import BaselineStats, HeuristicScorer, NodeBaseline, Scorer
from .windows import FEATURES, Window, frame_vector, make_window

BASELINE_LAG_TICKS = 4  # a sample joins the baseline only after this many quiet ticks


@dataclass
class _NodeState:
    baseline: NodeBaseline
    frames: deque[TelemetryFrame]
    pending: deque[tuple[np.ndarray, float]]
    last_obs: Obs | None = None
    last_score: float | None = None
    note: str | None = "Warming up"


@dataclass
class TickResult:
    timestamp: datetime
    predictions: dict[str, Prediction] = field(default_factory=dict)
    alert_events: list[AlertEvent] = field(default_factory=list)
    incident_events: list[IncidentEvent] = field(default_factory=list)
    live_incidents: list[Incident] = field(default_factory=list)
    scored_nodes: int = 0
    total_nodes: int = 0


class DetectionEngine:
    def __init__(
        self,
        graph: DependencyGraph,
        cfg: ScoringConfig,
        *,
        source: DataSource = DataSource.SIMULATION,
        interval_s: float = 5.0,
        scorer: Scorer | None = None,
        start_alert_id: int = 1,
        start_incident_number: int = 1,
        window_hook: Callable[[str, Window, BaselineStats], None] | None = None,
    ) -> None:
        self.window_hook = window_hook  # dataset generation records (window, baseline) pairs
        self.graph = graph
        self.cfg = cfg
        self.source = source
        self.interval_s = interval_s
        self.heuristic = HeuristicScorer(cfg)
        self.scorer: Scorer = scorer or self.heuristic
        self.start_alert_id = start_alert_id
        self.start_incident_number = start_incident_number
        self.alerts = AlertEngine(cfg.alerts, source, start_alert_id)
        self.incidents = IncidentManager(
            cfg.alerts, graph, source, next_number=start_incident_number
        )
        self.latest: dict[str, Prediction] = {}
        self.latest_frames: dict[str, TelemetryFrame] = {}
        self.ticks = 0
        self.last_timestamp: datetime | None = None
        self.episodes: dict[str, Episode] = {}
        self.nodes: dict[str, _NodeState] = {
            n.id: _NodeState(
                baseline=NodeBaseline(cfg.baseline),
                frames=deque(maxlen=cfg.window.length),
                pending=deque(maxlen=BASELINE_LAG_TICKS + 1),
            )
            for n in graph.topology.nodes
        }

    # ---- scoring ------------------------------------------------------------------------
    def _score_node(self, node_id: str, st: _NodeState) -> tuple[Prediction | None, Obs | None]:
        w = self.cfg.window
        if len(st.frames) < w.length:
            st.note = f"Warming up ({len(st.frames)} of {w.length} frames)"
            return None, None
        window = make_window(
            list(st.frames), interval_s=self.interval_s, max_gap_factor=w.max_gap_factor
        )
        if window.gaps:
            st.note = "Gap in the last window; not scored until it leaves the window"
            return None, None
        baseline = st.baseline.stats()
        if baseline is None:
            st.note = f"Warming up (baseline {st.baseline.n} of {self.cfg.baseline.min_ticks})"
            return None, None
        if self.window_hook is not None:
            self.window_hook(node_id, window, baseline)
        if isinstance(self.scorer, HeuristicScorer):
            pred, analysis = self.scorer.predict(window, baseline)
        else:
            pred = self.scorer.score(window, baseline)
            analysis = self.heuristic.analyse(window, baseline)
            if pred is None and getattr(self.scorer, "fallback_to_heuristic", False):
                # The model could not score this window (T51): say so, never pass it off as neural.
                pred, analysis = self.heuristic.predict(window, baseline)
        if pred is None:
            st.note = "Too many missing metrics to score"
            return None, None
        st.note = None
        res, res_metric = 0.0, None
        if analysis is not None:
            lc = self.cfg.localisation
            for m in lc.resource_metrics:
                z = analysis.z.get(m)
                if z is None:
                    continue
                v = min(
                    1.0,
                    max(
                        0.0,
                        (z - lc.resource_dead_zone)
                        / (lc.resource_saturation - lc.resource_dead_zone),
                    ),
                )
                if v > res:
                    res, res_metric = v, m
        return pred, Obs(window.end, pred.score, res, res_metric)

    def process_tick(self, frames: list[TelemetryFrame]) -> TickResult:
        if not frames:
            raise ValueError("process_tick needs at least one frame")
        ts = max(f.timestamp for f in frames)
        result = TickResult(timestamp=ts, total_nodes=len(self.nodes))
        for f in frames:
            st = self.nodes.get(f.node_id)
            if st is None:
                continue
            if st.frames and f.timestamp <= st.frames[-1].timestamp:
                continue  # duplicate or out of order: windows stay chronological
            st.frames.append(f)
            self.latest_frames[f.node_id] = f

        fresh = {f.node_id for f in frames}
        for node_id, st in self.nodes.items():
            if node_id not in fresh:
                continue
            pred, obs = self._score_node(node_id, st)
            vec = frame_vector(st.frames[-1])
            score = pred.score if pred else None
            st.last_score = score
            st.pending.append((vec, score or 0.0))
            if (
                len(st.pending) == st.pending.maxlen
                and max(s for _, s in st.pending) < self.cfg.baseline.freeze_above
            ):
                st.baseline.add(st.pending[0][0])
            if pred is not None:
                self.latest[node_id] = pred
                result.predictions[node_id] = pred
            else:
                self.latest.pop(node_id, None)
            obs = obs or Obs(st.frames[-1].timestamp, 0.0, 0.0)
            ep = update_episode(
                self.episodes.get(node_id), st.last_obs, obs, self.cfg.localisation.onset_score
            )
            if ep is not None:
                self.episodes[node_id] = ep
            st.last_obs = obs
        result.scored_nodes = sum(1 for n in self.nodes if n in self.latest)
        self.ticks += 1
        self.last_timestamp = ts

        # alerts -> incidents (alert objects are shared, so events carry the final state)
        result.alert_events = self.alerts.process(result.predictions)
        for ev in result.alert_events:
            pred = self.latest.get(ev.alert.node_id)
            ctx = self._context(ev.alert.node_id) if ev.kind == "raised" else None
            iev = self.incidents.on_alert(ev, pred, ctx)
            if iev is not None:
                result.incident_events.append(iev)
        self._relocalise(result)
        result.live_incidents = self.incidents.live()
        return result

    # ---- incidents ----------------------------------------------------------------------
    def _relocalise(self, result: TickResult) -> None:
        touched = {e.incident.id for e in result.incident_events}
        for inc in self.incidents.live():
            loc = localise(
                inc.node_id,
                self.episodes,
                self.graph,
                self.cfg.localisation,
                result.timestamp,
                self.interval_s,
                since=inc.opened_at,
            )
            old_top = inc.localisation.top if inc.localisation else None
            old_set = set(inc.localisation.anomalous_nodes) if inc.localisation else set()
            inc.localisation = loc
            if loc.top:
                if inc.fault_type is None:  # once diagnosed (Stage 3) the title names the fault
                    inc.title = f"Anomaly localised at {loc.top} ({self.graph.slices[loc.top]})"
                inc.prediction = self.latest.get(loc.top) or inc.prediction
                ctx = self._context(loc.top)
                ctx.affected_slices = sorted({self.graph.slices[n] for n in loc.anomalous_nodes})
                old = inc.graph_context
                if old and old.node_id == loc.top:  # keep what diagnosis recorded for this node
                    ctx.metric_relationships = old.metric_relationships
                inc.graph_context = ctx
            if loc.top != old_top or set(loc.anomalous_nodes) != old_set:
                if inc.id not in touched:
                    result.incident_events.append(IncidentEvent("updated", inc))
                    touched.add(inc.id)

    def _context(self, node_id: str, hops: int = 2) -> GraphContext:
        risks = {n: p.score for n, p in self.latest.items()}
        return GraphContext(
            node_id=node_id,
            neighbours=self.neighbours(node_id, hops, risks),
            affected_slices=[self.graph.slices[node_id]],
        )

    def neighbours(
        self, node_id: str, hops: int = 2, risks: dict[str, float] | None = None
    ) -> list[GraphNeighbour]:
        risks = risks if risks is not None else {n: p.score for n, p in self.latest.items()}
        out = []
        for node, (h, path, dirs, _kinds) in sorted(
            self.graph.neighbourhood(node_id, hops).items(), key=lambda kv: (kv[1][0], kv[0])
        ):
            out.append(
                GraphNeighbour(
                    node_id=node,
                    node_type=self.graph.types[node],
                    relationship=classify_relationship(dirs, path),
                    hops=h,
                    risk=risks.get(node),
                    path=path,
                )
            )
        return out

    def reset_alerting(self) -> None:
        """Forget alerts, incidents and episodes (and the ids they used); keep baselines/windows."""
        self.alerts = AlertEngine(self.cfg.alerts, self.source, self.start_alert_id)
        self.incidents.incidents.clear()
        self.incidents.next_number = self.start_incident_number
        self.episodes.clear()

    def finish_bootstrap(self) -> None:
        """End a replay of stored frames: forget alerts, incidents, episodes and windows.

        Baselines are kept. Windows are cleared because the replayed tail may contain a fault
        that no longer exists (the simulator state is not persisted), so scoring pauses until a
        fresh 12-step window has arrived.
        """
        self.reset_alerting()
        self.latest.clear()
        for st in self.nodes.values():
            st.frames.clear()
            st.pending.clear()
            st.last_obs = None
            st.last_score = None
            st.note = "Warming up"

    # ---- status -------------------------------------------------------------------------
    def info(self) -> EngineInfo:
        scored = sum(1 for n in self.nodes if n in self.latest)
        return EngineInfo(
            warming_up=scored == 0,
            scored_nodes=scored,
            total_nodes=len(self.nodes),
            mechanism=self.scorer.mechanism.value,
        )

    def node_evidence(self, node_id: str) -> list[MetricChange]:
        """Baseline vs recent value and deviation for every scorable metric of a node.

        Missing metrics are reported with null values, never filled in (T6).
        """
        st = self.nodes.get(node_id)
        baseline = st.baseline.stats() if st else None
        if st is None or baseline is None or not st.frames:
            return []
        h = self.cfg.heuristic
        window = make_window(
            list(st.frames),
            interval_s=self.interval_s,
            max_gap_factor=self.cfg.window.max_gap_factor,
        )
        out: list[MetricChange] = []
        for j, name in enumerate(FEATURES):
            col = window.values[:, j]
            ok = ~np.isnan(col)
            mean = baseline.mean[j]
            if not ok.any() or np.isnan(mean):
                out.append(
                    MetricChange(
                        metric=name,
                        baseline=None,
                        current=None,
                        change_pct=None,
                        z=None,
                        quality="unavailable",
                    )
                )
                continue
            recent = float(col[ok][-h.recent_steps :].mean())
            base = float(mean)
            out.append(
                MetricChange(
                    metric=name,
                    baseline=round(base, 6),
                    current=round(recent, 6),
                    change_pct=round((recent - base) / abs(base) * 100.0, 1)
                    if abs(base) > 1e-9
                    else None,
                    z=round((recent - base) / float(baseline.std[j]), 2),
                )
            )
        return out

    def node_note(self, node_id: str) -> str | None:
        st = self.nodes.get(node_id)
        return st.note if st else None

    def risk_of(self, node_id: str) -> RiskClass | None:
        p = self.latest.get(node_id)
        return risk_class(p.score, self.cfg.alerts) if p else None

    def stale_resolution(self, at: datetime | None = None) -> list[Incident]:
        return self.incidents.resolve_stale(at or utcnow())

    def all_alerts(self) -> list[Alert]:
        return [a for inc in self.incidents.incidents.values() for a in inc.alerts]


__all__ = ["DetectionEngine", "TickResult", "FEATURES"]
