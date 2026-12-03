"""Incident orchestrator: prediction, graph context, diagnosis, safety decision, simulation and audit.

One incident ID ties every step together. The orchestrator mutates the live `Incident` and returns what
must be persisted; it never touches anything outside the application (remediation is simulated only).
"""

from dataclasses import dataclass, field
from datetime import datetime

from ..detect.engine import DetectionEngine
from ..schemas.audit import AuditDecision, AuditEvent
from ..schemas.causal import CausalGraphResponse
from ..schemas.common import utcnow
from ..schemas.diagnosis import Diagnosis
from ..schemas.enums import AuditEventType, IncidentStatus, SafetyDecision
from ..schemas.incident import Incident
from ..schemas.safety import ActionSimulation, SafetyResult
from .actions import ActionCatalogue
from .context import DiagnosisContext, build_context
from .graphrag import GraphRetriever
from .kb import KnowledgeBase
from .providers import DiagnosisProvider, OfflineProvider, resolve_diagnosis
from .safety import SafetyGate
from .simulator import simulate_action

TERMINAL = {IncidentStatus.RESOLVED, IncidentStatus.CLOSED}


@dataclass
class Prepared:
    """Everything read from live state before the reasoner runs."""

    ctx: DiagnosisContext
    interval_widths: dict[str, float]


@dataclass
class Outcome:
    incident: Incident
    diagnosis: Diagnosis
    safety: SafetyResult
    simulation: ActionSimulation | None
    decision: AuditDecision
    events: list[AuditEvent] = field(default_factory=list)


class IncidentOrchestrator:
    def __init__(
        self,
        *,
        engine: DetectionEngine,
        kb: KnowledgeBase,
        provider: DiagnosisProvider,
        offline: OfflineProvider,
        catalogue: ActionCatalogue,
        gate: SafetyGate,
        diagnose_after_s: float = 15.0,
        start_decision: int = 1,
        start_event: int = 1,
        causal: CausalGraphResponse | None = None,
        retriever: GraphRetriever | None = None,
    ) -> None:
        self.engine = engine
        self.causal = causal
        self.retriever = retriever
        self.kb = kb
        self.provider = provider
        self.offline = offline
        self.catalogue = catalogue
        self.gate = gate
        self.diagnose_after_s = diagnose_after_s
        self.next_decision = start_decision
        self.next_event = start_event

    # ---- when to run ------------------------------------------------------------------------
    def due(self, inc: Incident, now: datetime) -> bool:
        """An open, undiagnosed incident is diagnosed once its localisation has had a moment to settle."""
        if inc.diagnosis is not None or inc.status != IncidentStatus.OPEN:
            return False
        if inc.localisation is None or not inc.localisation.ranked:
            return False
        return (now - inc.opened_at).total_seconds() >= self.diagnose_after_s

    # ---- the pipeline -----------------------------------------------------------------------
    def run(self, inc: Incident) -> Outcome:
        """Prepare, ask the reasoner and complete in one go (rules, tests and benchmarks)."""
        prepared = self.prepare(inc)
        return self.complete(inc, prepared, self.reason(prepared))

    def prepare(self, inc: Incident) -> Prepared:
        if inc.status in TERMINAL:
            raise ValueError(f"{inc.id} is {inc.status.value}; it can no longer be diagnosed")
        extra = {"retriever": self.retriever} if self.retriever else {}
        ctx = build_context(inc, self.engine, self.kb, self.causal, **extra)
        widths = {}
        for node in [ctx.node_id, *(n.node_id for n in ctx.graph.neighbours)]:
            pred = self.engine.latest.get(node)
            if pred and pred.interval:
                widths[node] = pred.interval.upper - pred.interval.lower
        return Prepared(ctx, widths)

    def reason(self, prepared: Prepared) -> Diagnosis:
        """The only slow part: it reads nothing but the prepared context."""
        return resolve_diagnosis(prepared.ctx, self.provider, self.offline)

    def complete(self, inc: Incident, prepared: Prepared, diagnosis: Diagnosis) -> Outcome:
        """Gate, simulate and audit. The safety gate decides, whoever diagnosed."""
        if inc.status in TERMINAL:
            raise ValueError(f"{inc.id} is {inc.status.value}; it can no longer be diagnosed")
        first = not inc.audit
        ctx = prepared.ctx
        width = prepared.interval_widths.get(diagnosis.affected_node)
        safety = self.gate.evaluate(
            diagnosis, node_id=diagnosis.affected_node, interval_width=width
        )
        permitted = safety.decision == SafetyDecision.PERMITTED
        simulation = None
        if permitted:
            before = {m.metric: m.current for m in ctx.abnormal}
            simulation = simulate_action(
                self.catalogue, inc.id, diagnosis.recommended_action, before
            )

        inc.diagnosis = diagnosis
        inc.safety_result = safety
        inc.simulation = simulation
        inc.graph_context = ctx.graph
        inc.fault_type = diagnosis.fault_type
        inc.title = diagnosis.root_cause
        inc.status = IncidentStatus.SIMULATED if permitted else IncidentStatus.ESCALATED

        now = utcnow()
        reason = (
            f"All {len(safety.checks)} safety checks passed; {diagnosis.recommended_action.value} simulated."
            if permitted
            else safety.summary
        )
        decision = AuditDecision(
            id=f"AUD-{self.next_decision:04d}",
            timestamp=now,
            incident_id=inc.id,
            fault_type=diagnosis.fault_type,
            node_id=diagnosis.affected_node,
            mechanism=ctx.mechanism,
            diagnosis_label=diagnosis.provider_label,
            action=diagnosis.recommended_action,
            decision=safety.decision,
            reason=reason,
            failed_checks=safety.failed_checks,
            constraints=safety.checks,
            diagnosis=diagnosis,
            simulation=simulation,
            source=inc.source.value,
        )
        self.next_decision += 1

        events: list[AuditEvent] = []

        def add(kind: AuditEventType, actor: str, summary: str, **details) -> None:
            events.append(
                AuditEvent(
                    id=f"EVT-{self.next_event:06d}",
                    timestamp=now,
                    incident_id=inc.id,
                    event_type=kind,
                    actor=actor,
                    summary=summary,
                    details=details,
                )
            )
            self.next_event += 1

        if first:
            for a in inc.alerts:
                add(
                    AuditEventType.ALERT_RAISED,
                    "system",
                    a.message,
                    alert_id=a.id,
                    node_id=a.node_id,
                    data_timestamp=a.timestamp.isoformat(),
                )
            add(
                AuditEventType.INCIDENT_OPENED,
                "system",
                f"{inc.id} opened at {inc.node_id}",
                data_timestamp=inc.opened_at.isoformat(),
            )
        actor = "llm" if diagnosis.provider.value == "llm" else "offline_rules"
        add(
            AuditEventType.DIAGNOSIS_CREATED,
            actor,
            diagnosis.root_cause,
            confidence=diagnosis.confidence,
            confidence_label=diagnosis.confidence_label,
            validation_passed=diagnosis.validation_passed,
            requires_human_review=diagnosis.requires_human_review,
        )
        add(
            AuditEventType.SAFETY_EVALUATED,
            "system",
            safety.summary,
            action=safety.action.value,
            decision=safety.decision.value,
            failed_checks=safety.failed_checks,
        )
        if permitted:
            add(
                AuditEventType.ACTION_SIMULATED,
                "system",
                f"{diagnosis.recommended_action.value} simulated; nothing real was changed",
                simulated=True,
            )
        else:
            add(
                AuditEventType.ESCALATED_TO_HUMAN,
                "system",
                reason,
                failed_checks=safety.failed_checks,
            )
        inc.audit.extend(events)
        return Outcome(inc, diagnosis, safety, simulation, decision, events)
