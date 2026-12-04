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
from .providers import DiagnosisProvider, OfflineProvider, provisional_ready, resolve_diagnosis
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
        provisional_after_s: float | None = None,
    ) -> None:
        self.provisional_after_s = provisional_after_s
        self._provisional: dict[str, Diagnosis] = {}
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

    def provisional_due(self, inc: Incident, now: datetime) -> bool:
        """Between the earliest point and the re-check, until one provisional record exists."""
        if self.provisional_after_s is None or self.provisional_after_s < 0:
            return False
        if inc.diagnosis is not None or inc.status != IncidentStatus.OPEN:
            return False
        if inc.provisional_decision_id or not (inc.localisation and inc.localisation.ranked):
            return False
        age = (now - inc.opened_at).total_seconds()
        return self.provisional_after_s <= age < self.diagnose_after_s

    def run_provisional(self, inc: Incident) -> Outcome | None:
        """Record an early offline diagnosis, if the signature is clear. Nothing is acted on.

        The incident stays open and undiagnosed; `complete` re-checks it later and appends a second
        record. The gate is evaluated and stored, but no action is simulated.
        """
        prepared = self.prepare(inc)
        if not provisional_ready(prepared.ctx):
            return None
        diagnosis = resolve_diagnosis(prepared.ctx, self.offline, self.offline)
        safety = self.gate.evaluate(
            diagnosis,
            node_id=diagnosis.affected_node,
            interval_width=prepared.interval_widths.get(diagnosis.affected_node),
        )
        wait_s = self.diagnose_after_s
        reason = (
            f"Provisional: no action until the re-check {wait_s:g} s after the incident opened. "
            f"Gate on this early evidence: {safety.summary}"
        )
        first = not inc.audit
        now = utcnow()
        decision = self._decision(
            prepared, inc, diagnosis, safety, None, reason, now, "provisional"
        )
        events: list[AuditEvent] = []
        add = self._adder(inc, events, now)
        if first:
            self._opening_events(inc, add)
        add(
            AuditEventType.DIAGNOSIS_CREATED,
            "offline_rules",
            f"Provisional diagnosis: {diagnosis.root_cause}",
            stage="provisional",
            decision_id=decision.id,
            confidence=diagnosis.confidence,
            confidence_label=diagnosis.confidence_label,
        )
        add(
            AuditEventType.SAFETY_EVALUATED,
            "system",
            reason,
            stage="provisional",
            action=safety.action.value,
            action_taken=False,
            failed_checks=safety.failed_checks,
        )
        inc.audit.extend(events)
        inc.provisional_decision_id = decision.id
        self._provisional[inc.id] = diagnosis
        return Outcome(inc, diagnosis, safety, None, decision, events)

    def _decision(
        self, prepared, inc, diagnosis, safety, simulation, reason, now, stage, **extra
    ) -> AuditDecision:
        decision = AuditDecision(
            id=f"AUD-{self.next_decision:04d}",
            timestamp=now,
            incident_id=inc.id,
            fault_type=diagnosis.fault_type,
            node_id=diagnosis.affected_node,
            mechanism=prepared.ctx.mechanism,
            diagnosis_label=diagnosis.provider_label,
            action=diagnosis.recommended_action,
            decision=safety.decision,
            reason=reason,
            failed_checks=safety.failed_checks,
            constraints=safety.checks,
            diagnosis=diagnosis,
            simulation=simulation,
            source=inc.source.value,
            stage=stage,
            **extra,
        )
        self.next_decision += 1
        return decision

    def _adder(self, inc: Incident, events: list[AuditEvent], now: datetime):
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

        return add

    @staticmethod
    def _opening_events(inc: Incident, add) -> None:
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

    @staticmethod
    def _changes(before: Diagnosis | None, after: Diagnosis) -> str:
        if before is None:
            return "provisional diagnosis not held in memory; not compared"
        parts = [
            f"{label} {old} -> {new}"
            for label, old, new in (
                (
                    "fault",
                    getattr(before.fault_type, "value", None),
                    getattr(after.fault_type, "value", None),
                ),
                ("node", before.affected_node, after.affected_node),
                ("action", before.recommended_action.value, after.recommended_action.value),
            )
            if old != new
        ]
        return "; ".join(parts) or "unchanged"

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
        recheck_done = inc.diagnosis is not None  # a later operator re-run is its own record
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
        amends = None if recheck_done else inc.provisional_decision_id
        changes = self._changes(self._provisional.pop(inc.id, None), diagnosis) if amends else None
        stage = "confirmed" if amends else "single"
        decision = self._decision(
            prepared,
            inc,
            diagnosis,
            safety,
            simulation,
            reason,
            now,
            stage,
            amends=amends,
            changes=changes,
        )

        events: list[AuditEvent] = []
        add = self._adder(inc, events, now)
        if first:
            self._opening_events(inc, add)
        actor = "llm" if diagnosis.provider.value == "llm" else "offline_rules"
        add(
            AuditEventType.DIAGNOSIS_CREATED,
            actor,
            diagnosis.root_cause
            if not amends
            else f"Re-check of {amends} ({changes}): {diagnosis.root_cause}",
            stage=stage,
            decision_id=decision.id,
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
