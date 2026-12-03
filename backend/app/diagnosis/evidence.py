"""The numbered evidence handed to a reasoner: E1, E2, ... (T84).

The same list is shown on the Diagnosis page with a Used column. It holds only structured facts
from this incident: abnormal measurements, learned metric edges, retrieved incidents and the
topology neighbourhood. Leaving a part of the context empty removes its evidence, which is how the
ablation variants are built.
"""

from ..schemas.rag import EvidenceItem
from .context import DiagnosisContext, phrase

METRIC_LABEL = {
    "cpu": "CPU",
    "memory": "Memory",
    "latency_ms": "Latency",
    "packet_loss": "Packet loss",
    "throughput_mbps": "Throughput",
    "prb_utilization": "PRB utilization",
}
SOURCE = {
    "metric": "Telemetry",
    "causal": "Causal graph",
    "incident": "Incident graph",
    "topology": "Topology",
}


MAX_INCIDENTS = 4  # keeps the prompt, and so the model's latency, bounded


def fmt_change(metric: str, baseline: float | None, current: float | None) -> str:
    if baseline is None or current is None:
        return "not available"
    unit = {"latency_ms": " ms", "throughput_mbps": " Mbps"}.get(metric)
    if unit is None:
        return f"{baseline * 100:.1f}% to {current * 100:.1f}%"
    return f"{baseline:.1f} to {current:.1f}{unit}"


def build_evidence(ctx: DiagnosisContext) -> list[EvidenceItem]:
    items: list[tuple[str, str]] = []
    for m in sorted(
        (m for m in ctx.abnormal if m.z is not None and abs(m.z) >= 3),
        key=lambda m: -abs(m.z or 0),
    ):
        items.append(
            (
                "metric",
                f"{METRIC_LABEL.get(m.metric, m.metric)} {fmt_change(m.metric, m.baseline, m.current)}"
                f" ({phrase(m.metric, m.z or 0)}, z {m.z:+.1f}) at {ctx.node_id}",
            )
        )
    normal = [m for m in ctx.abnormal if m.z is not None and abs(m.z) < 3]
    if normal:
        items.append(
            (
                "metric",
                f"Within normal range at {ctx.node_id}: "
                + ", ".join(
                    f"{METRIC_LABEL.get(m.metric, m.metric)} (z {m.z:+.1f})" for m in normal
                ),
            )
        )
    for r in ctx.graph.metric_relationships:
        weight = (
            f"weight {r.weight:+.2f}, stability {r.stability:.2f}" if r.weight is not None else ""
        )
        items.append(
            (
                "causal",
                f"Learned edge {METRIC_LABEL.get(r.cause_metric, r.cause_metric)} -> "
                f"{METRIC_LABEL.get(r.effect_metric, r.effect_metric)} ({weight}): "
                "plausible, not proven causal",
            )
        )
    for i in ctx.rag.incidents[:MAX_INCIDENTS] if ctx.rag else []:
        had = ", ".join(i.symptoms) or "none"
        shared = ", ".join(i.shared_symptoms) or "none"
        done = f"; action taken: {i.action}" if i.action else ""
        items.append(
            (
                "incident",
                f"{i.id} {i.title} (similarity {i.similarity:.2f}): fault {i.fault_type}; "
                f"it had: {had}; shared with now: {shared}{done}",
            )
        )
    if ctx.graph.neighbours:
        names = "; ".join(
            f"{n.node_id} {n.relationship}, {n.hops} hop"
            + (f", risk {n.risk:.2f}" if n.risk is not None else "")
            for n in ctx.graph.neighbours
        )
        items.append(("topology", f"Neighbours of {ctx.node_id}: {names}"))
    for line in ctx.localisation_evidence[:2]:
        items.append(("topology", f"Localisation of {ctx.node_id}: {line}"))
    return [EvidenceItem(id=f"E{n}", kind=k, text=t) for n, (k, t) in enumerate(items, 1)]


def supporting_line(item: EvidenceItem) -> str:
    """The `text|Source` form used by `Diagnosis.supporting_evidence`."""
    return f"{item.text}|{SOURCE[item.kind]}"


def mark_used(
    items: list[EvidenceItem],
    ctx: DiagnosisContext,
    supporting: list[str],
    cited_ids: list[str] | None,
    fault: str | None,
) -> list[EvidenceItem]:
    """yes: the diagnosis cites it. weak: a retrieved incident of a different fault. no: unused."""
    cited = set(cited_ids or [])
    text = " ".join(supporting)
    metrics = {s.split(" ", 1)[0] for s in supporting if s.endswith("|Telemetry")}
    incident_fault = {i.id: i.fault_type for i in ctx.rag.incidents} if ctx.rag else {}
    out = []
    for item in items:
        used = "yes" if item.id in cited else "no"
        if used == "no" and cited_ids is None:  # offline rules cite by content, not by id
            if item.kind == "metric" and item.text.split(" ", 1)[0] in metrics:
                used = "yes"
            elif item.kind == "incident" and f"incident {item.text.split(' ', 1)[0]}," in text:
                used = "yes"
            elif item.kind == "topology" and (
                "|Localisation" in text
                if item.text.startswith("Localisation")
                else "|Topology" in text
            ):
                used = "yes"
        if used == "no" and item.kind == "incident":
            other = incident_fault.get(item.text.split(" ", 1)[0])
            if fault and other and other != fault:
                used = "weak"
        out.append(item.model_copy(update={"used": used}))
    return out
