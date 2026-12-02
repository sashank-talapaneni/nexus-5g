"""Alert engine (hysteresis, per-node de-duplication) and incident manager (T40, T41)."""

from dataclasses import dataclass, field
from datetime import datetime

from ..config_loader import AlertConfig
from ..schemas.alert import Alert
from ..schemas.enums import AlertSeverity, DataSource, IncidentStatus, RiskClass
from ..schemas.graph import GraphContext
from ..schemas.incident import Incident
from ..schemas.prediction import Prediction
from ..topology.graph import DependencyGraph

# Allowed lifecycle moves. Stage 3 adds diagnosis; later values stay reachable (T41).
TRANSITIONS: dict[IncidentStatus, set[IncidentStatus]] = {
    IncidentStatus.OPEN: {
        IncidentStatus.DIAGNOSING,
        IncidentStatus.DIAGNOSED,
        IncidentStatus.ESCALATED,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.DIAGNOSING: {
        IncidentStatus.DIAGNOSED,
        IncidentStatus.ESCALATED,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.DIAGNOSED: {
        IncidentStatus.SIMULATED,
        IncidentStatus.ESCALATED,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.SIMULATED: {IncidentStatus.RESOLVED, IncidentStatus.CLOSED},
    IncidentStatus.ESCALATED: {IncidentStatus.RESOLVED, IncidentStatus.CLOSED},
    IncidentStatus.RESOLVED: {IncidentStatus.CLOSED},
    IncidentStatus.CLOSED: set(),
}
LIVE_STATUSES = {
    IncidentStatus.OPEN,
    IncidentStatus.DIAGNOSING,
    IncidentStatus.DIAGNOSED,
    IncidentStatus.SIMULATED,
    IncidentStatus.ESCALATED,
}


def risk_class(score: float | None, cfg: AlertConfig) -> RiskClass | None:
    if score is None:
        return None
    if score >= cfg.risk_high:
        return RiskClass.HIGH
    if score >= cfg.risk_medium:
        return RiskClass.MEDIUM
    return RiskClass.LOW


@dataclass
class AlertEvent:
    kind: str  # raised | upgraded | cleared
    alert: Alert


@dataclass
class _NodeAlertState:
    above: int = 0
    below: int = 0
    alert: Alert | None = None


def _message(node_id: str, severity: AlertSeverity, pred: Prediction) -> str:
    top = ", ".join(f"{f.metric} {f.direction}" for f in pred.features[:3]) or "no single metric"
    return f"{node_id}: {severity.value} risk {pred.score:.2f} ({top})"


class AlertEngine:
    def __init__(self, cfg: AlertConfig, source: DataSource, start_id: int = 1) -> None:
        self.cfg = cfg
        self.source = source
        self.next_id = start_id
        self.state: dict[str, _NodeAlertState] = {}

    def active_alert(self, node_id: str) -> Alert | None:
        st = self.state.get(node_id)
        return st.alert if st else None

    def active_alerts(self) -> list[Alert]:
        return [st.alert for st in self.state.values() if st.alert is not None]

    def _severity(self, score: float) -> AlertSeverity:
        return AlertSeverity.FAULT if score >= self.cfg.fault_score else AlertSeverity.WARNING

    def process(self, predictions: dict[str, Prediction]) -> list[AlertEvent]:
        cfg = self.cfg
        events: list[AlertEvent] = []
        for node_id in sorted(predictions):
            pred = predictions[node_id]
            s = pred.score
            st = self.state.setdefault(node_id, _NodeAlertState())
            if st.alert is not None:
                alert = st.alert
                alert.peak_score = max(alert.peak_score or 0.0, s)
                if s < cfg.clear_score:
                    st.below += 1
                else:
                    st.below = 0
                if st.below >= cfg.clear_ticks:
                    alert.active = False
                    alert.cleared_at = pred.timestamp
                    st.alert, st.above, st.below = None, 0, 0
                    events.append(AlertEvent("cleared", alert))
                    continue
                if alert.severity == AlertSeverity.WARNING and s >= cfg.fault_score:
                    alert.severity = AlertSeverity.FAULT
                    alert.score = s
                    alert.message = _message(node_id, alert.severity, pred)
                    events.append(AlertEvent("upgraded", alert))
                continue
            st.above = st.above + 1 if s >= cfg.warning_score else 0
            if st.above >= cfg.raise_ticks or s >= cfg.immediate_score:
                severity = self._severity(s)
                alert = Alert(
                    id=f"ALT-{self.next_id:05d}",
                    timestamp=pred.timestamp,
                    node_id=node_id,
                    slice_id=pred.slice_id,
                    severity=severity,
                    score=s,
                    mechanism=pred.mechanism,
                    source=self.source,
                    message=_message(node_id, severity, pred),
                    peak_score=s,
                )
                self.next_id += 1
                st.alert, st.above, st.below = alert, 0, 0
                events.append(AlertEvent("raised", alert))
        return events


class IncidentError(ValueError):
    pass


@dataclass
class IncidentEvent:
    kind: str  # opened | updated | resolved
    incident: Incident


@dataclass
class IncidentManager:
    cfg: AlertConfig
    graph: DependencyGraph
    source: DataSource
    next_number: int = 1
    incidents: dict[str, Incident] = field(default_factory=dict)

    def live(self) -> list[Incident]:
        return [i for i in self.incidents.values() if i.status in LIVE_STATUSES]

    def incident_for_node(self, node_id: str) -> Incident | None:
        """The live incident that has an alert on this node, newest first."""
        for inc in sorted(self.live(), key=lambda i: i.id, reverse=True):
            if any(a.node_id == node_id for a in inc.alerts):
                return inc
        return None

    def _find_joinable(self, node_id: str) -> Incident | None:
        best: tuple[int, str, Incident] | None = None
        for inc in self.live():
            hops = [self.graph.hops(node_id, a.node_id) for a in inc.alerts]
            near = [h for h in hops if h is not None and h <= self.cfg.incident_join_hops]
            if near:
                cand = (min(near), inc.id, inc)
                if best is None or cand[:2] < best[:2]:
                    best = cand
        return best[2] if best else None

    def _new_id(self) -> str:
        n = self.next_number
        self.next_number += 1
        return f"INC-{n:03d}"

    @staticmethod
    def _title(node_id: str, slice_id: str) -> str:
        return f"Anomaly localised at {node_id} ({slice_id})"

    def transition(self, incident: Incident, new: IncidentStatus, at: datetime) -> None:
        if new == incident.status:
            return
        if new not in TRANSITIONS[incident.status]:
            raise IncidentError(f"cannot move {incident.id} from {incident.status} to {new}")
        incident.status = new
        if new in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED) and incident.closed_at is None:
            incident.closed_at = at

    def on_alert(
        self,
        event: AlertEvent,
        prediction: Prediction | None,
        neighbourhood_context: GraphContext | None,
    ) -> IncidentEvent | None:
        alert = event.alert
        if event.kind == "raised":
            inc = self._find_joinable(alert.node_id)
            if inc is None:
                inc = Incident(
                    id=self._new_id(),
                    status=IncidentStatus.OPEN,
                    title=self._title(alert.node_id, alert.slice_id),
                    opened_at=alert.timestamp,
                    node_id=alert.node_id,
                    slice_id=alert.slice_id,
                    source=self.source,
                    alerts=[alert],
                    prediction=prediction,
                    graph_context=neighbourhood_context,
                    peak_score=alert.score,
                )
                alert.incident_id = inc.id
                inc.risk = risk_class(inc.peak_score, self.cfg)
                self.incidents[inc.id] = inc
                return IncidentEvent("opened", inc)
            alert.incident_id = inc.id
            inc.alerts.append(alert)
            self._refresh(inc)
            return IncidentEvent("updated", inc)
        # upgraded or cleared: the Alert object is shared, so only the aggregate changes
        if alert.incident_id and alert.incident_id in self.incidents:
            inc = self.incidents[alert.incident_id]
            was = inc.status
            self._refresh(inc)
            if event.kind == "cleared" and not any(a.active for a in inc.alerts):
                self.transition(inc, IncidentStatus.RESOLVED, alert.cleared_at or alert.timestamp)
            return IncidentEvent(
                "resolved"
                if inc.status != was and inc.status == IncidentStatus.RESOLVED
                else "updated",
                inc,
            )
        return None

    def _refresh(self, inc: Incident) -> None:
        inc.peak_score = max(
            [a.peak_score or a.score for a in inc.alerts] + [inc.peak_score or 0.0]
        )
        inc.risk = risk_class(inc.peak_score, self.cfg)

    def resolve_stale(self, at: datetime) -> list[Incident]:
        """Close incidents left open by a previous server run (T41)."""
        out = []
        for inc in self.live():
            for a in inc.alerts:
                if a.active:
                    a.active = False
                    a.cleared_at = at
            self.transition(inc, IncidentStatus.RESOLVED, at)
            out.append(inc)
        return out
