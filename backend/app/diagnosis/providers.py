"""Diagnosis providers (T8, T19): one interface, a deterministic offline provider, strict validation.

A provider turns a compact `DiagnosisContext` into a proposed diagnosis. Whatever it returns is
untrusted: it is validated with Pydantic against the roadmap 11.3/11.4 fields, the action must be in
the approved catalogue, and anything malformed is replaced by the offline diagnosis with
`requires_human_review` set. A well-formed answer whose fault type contradicts the telemetry is
kept but fails validation, so the safety gate escalates it. Nothing a provider returns is ever executed.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import ConfigDict, Field, ValidationError

from ..schemas.common import ApiModel
from ..schemas.diagnosis import Diagnosis, MetricChange, SimilarIncident
from ..schemas.enums import ActionName, FaultType, NodeType, RiskClass
from ..schemas.enums import DiagnosisProvider as ProviderKind
from .actions import ActionCatalogue
from .context import DiagnosisContext, phrase

NODE_LABEL = {
    NodeType.GNB: "gNB",
    NodeType.ROUTER: "Router",
    NodeType.UPF: "UPF",
    NodeType.APP: "Application",
}
FAULT_LABEL = {
    FaultType.CONGESTION: "congestion",
    FaultType.CPU_OVERLOAD: "CPU overload",
    FaultType.PACKET_LOSS: "packet loss",
    FaultType.VNF_DEGRADATION: "VNF degradation",
    FaultType.LATENCY_SPIKE: "latency spike",
}
CONFIDENCE_NOTE = "confidence, not calibrated"
METRIC_LABEL = {
    "cpu": "CPU",
    "memory": "Memory",
    "latency_ms": "Latency",
    "packet_loss": "Packet loss",
    "throughput_mbps": "Throughput",
    "prb_utilization": "PRB utilization",
}

# Offline fault rules, on the deviation (z) of the root node's metrics from its quiet baseline.
# Checked in this order; the first rule that matches decides the fault category.
Z_PRB, Z_MEMORY, Z_CPU, Z_LOSS, Z_LATENCY = 3.0, 3.0, 4.5, 6.0, 5.0
MEMORY_VS_CPU = (
    0.5  # memory must deviate at least this much relative to CPU to call it VNF degradation
)


class ProviderOutput(ApiModel):
    """What a provider must return (roadmap 11.3/11.4). Unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")

    root_cause: str = Field(min_length=3, max_length=300)
    supporting_evidence: list[str] = Field(max_length=12)
    recommended_action: ActionName
    risk_classification: RiskClass
    requires_human_review: bool
    confidence: float = Field(ge=0, le=1)
    fault_type: FaultType | None = None
    action_rationale: str = Field(default="", max_length=400)


class DiagnosisProvider(Protocol):
    kind: ProviderKind
    label: str

    def diagnose(self, ctx: DiagnosisContext) -> Any:
        """Return a dict (or ProviderOutput) with the fields of `ProviderOutput`."""
        ...


@dataclass
class Classification:
    fault: FaultType
    rule: str
    strength: float  # 0-1, how far past its threshold the deciding metric is
    matched: bool


def classify(ctx: DiagnosisContext) -> Classification:
    z = ctx.z

    def strength(value: float, threshold: float) -> float:
        return max(0.0, min(1.0, value / (2 * threshold)))

    if z("prb_utilization") >= Z_PRB:
        return Classification(
            FaultType.CONGESTION,
            "PRB utilization far above baseline",
            strength(z("prb_utilization"), Z_PRB),
            True,
        )
    if z("memory") >= Z_MEMORY and z("memory") >= MEMORY_VS_CPU * z("cpu"):
        return Classification(
            FaultType.VNF_DEGRADATION,
            "memory far above baseline together with CPU and latency",
            strength(z("memory"), Z_MEMORY),
            True,
        )
    if z("cpu") >= Z_CPU:
        return Classification(
            FaultType.CPU_OVERLOAD,
            "CPU far above baseline with normal memory and PRB",
            strength(z("cpu"), Z_CPU),
            True,
        )
    if z("packet_loss") >= Z_LOSS and z("packet_loss") > z("latency_ms"):
        return Classification(
            FaultType.PACKET_LOSS,
            "packet loss dominates while latency barely moves",
            strength(z("packet_loss"), Z_LOSS),
            True,
        )
    if z("latency_ms") >= Z_LATENCY:
        return Classification(
            FaultType.LATENCY_SPIKE,
            "latency far above baseline with no resource or loss symptom",
            strength(z("latency_ms"), Z_LATENCY),
            True,
        )
    # No rule matched: lean on the closest knowledge-base incident and say so.
    if ctx.retrieved:
        return Classification(
            ctx.retrieved[0][0].fault_type,
            "no clear metric signature; closest knowledge-base incident used",
            0.0,
            False,
        )
    return Classification(FaultType.LATENCY_SPIKE, "no clear metric signature", 0.0, False)


def _fmt_change(m: MetricChange) -> str:
    if m.baseline is None or m.current is None:
        return "not available"
    unit = {"latency_ms": " ms", "throughput_mbps": " Mbps"}.get(m.metric)
    if unit is None:
        return f"{m.baseline * 100:.1f}% to {m.current * 100:.1f}%"
    return f"{m.baseline:.1f} to {m.current:.1f}{unit}"


class OfflineProvider:
    kind = ProviderKind.OFFLINE
    label = "Offline rules"

    def __init__(self, catalogue: ActionCatalogue) -> None:
        self.catalogue = catalogue

    def diagnose(self, ctx: DiagnosisContext) -> dict[str, Any]:
        cls = classify(ctx)
        action = self.catalogue.recommend(cls.fault, ctx.node_type)
        spec = self.catalogue.spec(action)
        kb_best = ctx.kb_best_by_fault.get(cls.fault, 0.0)
        confidence = round(
            0.35 * min(1.0, ctx.risk_score)
            + 0.25 * cls.strength
            + 0.25 * min(1.0, kb_best / 0.6)
            + 0.15 * ctx.localisation_score,
            3,
        )
        slices = ", ".join(ctx.graph.affected_slices) or ctx.slice_id
        if len(ctx.graph.affected_slices) <= 1:
            where = f"{ctx.node_id} ({ctx.slice_id})"
        else:
            where = f"{ctx.node_id} (shared fabric, slices {slices})"
        evidence: list[str] = []
        strong = sorted(
            (m for m in ctx.abnormal if m.z is not None and abs(m.z) >= 3),
            key=lambda m: -abs(m.z or 0),
        )
        for m in strong[:4]:
            evidence.append(
                f"{METRIC_LABEL[m.metric]} {_fmt_change(m)} ({phrase(m.metric, m.z or 0)}, z {m.z:+.1f})|Telemetry"
            )
        evidence.append(f"Rule: {cls.rule}|Offline rules")
        evidence.extend(f"{e}|Localisation" for e in ctx.localisation_evidence[:2])
        others = [n for n in ctx.graph.neighbours if n.risk is not None and n.risk >= 0.3]
        if others:
            names = ", ".join(f"{n.node_id} ({n.relationship})" for n in others[:4])
            evidence.append(f"Also abnormal: {names}|Topology")
        if ctx.retrieved:
            top, match = ctx.retrieved[0]
            evidence.append(
                f"Closest past incident {top.id}, {top.title} (match {match:.2f})|Incident KB"
            )
        return {
            "root_cause": f"{NODE_LABEL[ctx.node_type]} {FAULT_LABEL[cls.fault]} at {where}",
            "supporting_evidence": evidence[:12],
            "recommended_action": action.value,
            "risk_classification": spec.risk.value,
            "requires_human_review": not cls.matched,
            "confidence": max(0.0, min(1.0, confidence)),
            "fault_type": cls.fault.value,
            "action_rationale": f"{spec.label}: catalogue action for {FAULT_LABEL[cls.fault]} on a {ctx.node_type.value}.",
        }


def _diagnosis(
    ctx: DiagnosisContext,
    out: ProviderOutput,
    *,
    kind: ProviderKind,
    label: str,
    notes: list[str],
    passed: bool,
    force_review: bool,
) -> Diagnosis:
    return Diagnosis(
        incident_id=ctx.incident_id,
        affected_node=ctx.node_id,
        root_cause=out.root_cause,
        supporting_evidence=out.supporting_evidence,
        recommended_action=out.recommended_action,
        risk_classification=out.risk_classification,
        requires_human_review=out.requires_human_review or force_review,
        provider=kind,
        confidence=out.confidence,
        confidence_label=CONFIDENCE_NOTE,
        similar_incidents=[
            SimilarIncident(kb_id=i.id, title=i.title, match=round(m, 3)) for i, m in ctx.retrieved
        ],
        validation_passed=passed,
        validation_notes=notes,
        provider_label=label,
        fault_type=out.fault_type,
        abnormal_metrics=ctx.abnormal,
        action_rationale=out.action_rationale,
    )


def resolve_diagnosis(
    ctx: DiagnosisContext, provider: DiagnosisProvider, offline: OfflineProvider
) -> Diagnosis:
    """Run `provider`, validate its output, and fall back to the offline diagnosis if it is unusable."""
    problems: list[str] = []
    raw: Any = None
    try:
        raw = provider.diagnose(ctx)
    except Exception as exc:  # noqa: BLE001  any provider failure must degrade safely
        problems.append(f"provider raised {type(exc).__name__}")
    out: ProviderOutput | None = None
    if not problems:
        try:
            out = raw if isinstance(raw, ProviderOutput) else ProviderOutput.model_validate(raw)
        except ValidationError as exc:
            problems = [
                f"{'.'.join(str(p) for p in e['loc']) or 'output'}: {e['msg']}"
                for e in exc.errors()[:4]
            ]
        except Exception:  # noqa: BLE001
            problems = ["output is not a JSON object with the required fields"]
    if out is not None:
        # Roadmap 11.4: a well-formed answer must also agree with the telemetry. A contradicting
        # one is kept as the provider gave it (so it is seen and scored as wrong), but it fails
        # validation, which fails the safety gate's "Action valid" check and asks for a person.
        cls = classify(ctx)
        consistent = not cls.matched or out.fault_type == cls.fault
        if not cls.matched:
            evidence_note = (
                "pass: No clear metric signature to check against; human review requested"
            )
        elif consistent:
            evidence_note = "pass: Evidence consistent with telemetry"
        else:
            said = out.fault_type.value if out.fault_type else "no fault type"
            evidence_note = (
                f"fail: Evidence consistent with telemetry (answer says {said}, the metrics "
                f"show {cls.fault.value}: {cls.rule})"
            )
        notes = [
            "pass: Required fields present and typed",
            "pass: Action belongs to the approved catalogue",
            "pass: Confidence between 0 and 1",
            evidence_note,
            f"pass: Diagnosis source labelled {provider.label}",
        ]
        return _diagnosis(
            ctx,
            out,
            kind=provider.kind,
            label=provider.label,
            notes=notes,
            passed=consistent,
            force_review=not (cls.matched and consistent),
        )
    fallback = ProviderOutput.model_validate(offline.diagnose(ctx))
    notes = [f"fail: {p}" for p in problems] + [
        "pass: Offline diagnosis used instead",
        "pass: Human review requested",
    ]
    return _diagnosis(
        ctx,
        fallback,
        kind=offline.kind,
        label=offline.label,
        notes=notes,
        passed=False,
        force_review=True,
    )
