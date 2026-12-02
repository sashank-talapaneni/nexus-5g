"""GraphRAG context: the affected node, its neighbours, relationships and evidence. Compact on purpose."""

from dataclasses import dataclass, field

from ..detect.engine import DetectionEngine
from ..schemas.diagnosis import MetricChange
from ..schemas.enums import FaultType, Mechanism, NodeType
from ..schemas.graph import GraphContext, GraphNeighbour, MetricRelationship
from ..schemas.incident import Incident
from .kb import KbIncident, KnowledgeBase

MAX_NEIGHBOURS = 8

# Plausible relationships between abnormal metrics (directional priors, T23e). Never "causal proof".
METRIC_PRIORS = [
    ("cpu", "latency_ms"),
    ("prb_utilization", "latency_ms"),
    ("memory", "latency_ms"),
    ("latency_ms", "packet_loss"),
    ("packet_loss", "throughput_mbps"),
    ("prb_utilization", "throughput_mbps"),
]


@dataclass
class DiagnosisContext:
    incident_id: str
    node_id: str  # ranked source (localisation top, else the detected node)
    detected_node: str
    node_type: NodeType
    slice_id: str
    mechanism: Mechanism | None
    risk_score: float
    localisation_score: float
    localisation_evidence: list[str]
    alert_message: str
    abnormal: list[MetricChange]
    graph: GraphContext
    retrieved: list[tuple[KbIncident, float]] = field(default_factory=list)
    query: str = ""
    kb_best_by_fault: dict[FaultType, float] = field(default_factory=dict)

    def metric(self, name: str) -> MetricChange | None:
        return next((m for m in self.abnormal if m.metric == name), None)

    def z(self, name: str) -> float:
        m = self.metric(name)
        return m.z if m and m.z is not None else 0.0

    def prompt_payload(self) -> dict:
        """Compact structured context for hosted providers. Everything inside is untrusted data (T28)."""
        return {
            "incident_id": self.incident_id,
            "node": {"id": self.node_id, "type": self.node_type.value, "slice": self.slice_id},
            "mechanism": self.mechanism.value if self.mechanism else None,
            "risk_score": self.risk_score,
            "abnormal_metrics": [
                m.model_dump() for m in self.abnormal if m.z is not None and abs(m.z) >= 3
            ],
            "neighbours": [
                {"id": n.node_id, "relationship": n.relationship, "hops": n.hops, "risk": n.risk}
                for n in self.graph.neighbours
            ],
            "similar_incidents": [
                {
                    "id": i.id,
                    "title": i.title,
                    "fault_type": i.fault_type.value,
                    "match": round(m, 3),
                }
                for i, m in self.retrieved
            ],
        }


def phrase(metric: str, z: float) -> str:
    """Words for a metric deviation, in the vocabulary the knowledge base is written in."""
    if metric == "cpu":
        return "cpu very high" if z >= 8 else "cpu high" if z >= 3 else "cpu normal"
    if metric == "memory":
        return "memory high" if z >= 4 else "memory slightly up" if z >= 1.5 else "memory normal"
    if metric == "latency_ms":
        return "latency very high" if z >= 15 else "latency high" if z >= 3 else "latency normal"
    if metric == "packet_loss":
        return (
            "packet loss very high"
            if z >= 15
            else "packet loss up"
            if z >= 3
            else "packet loss normal"
        )
    if metric == "throughput_mbps":
        return (
            "throughput low"
            if z <= -3
            else "throughput slightly low"
            if z <= -1.5
            else "throughput normal"
        )
    if metric == "prb_utilization":
        return "prb utilization high" if z >= 4 else "prb utilization normal"
    return f"{metric} unchanged"


def query_text(node_type: NodeType, abnormal: list[MetricChange]) -> str:
    parts = [f"component {node_type.value}"]
    parts += [phrase(m.metric, m.z) for m in abnormal if m.z is not None]
    return ". ".join(parts)


def compact_graph(
    engine: DetectionEngine, node_id: str, anomalous: list[str], slices: list[str]
) -> GraphContext:
    """1-hop neighbours, anomalous nodes and nothing else, capped so a router fault stays readable."""
    risks = {n: p.score for n, p in engine.latest.items()}
    all_n = engine.neighbours(node_id, 2, risks)
    keep = [n for n in all_n if n.hops == 1 or n.node_id in anomalous]
    keep.sort(key=lambda n: (n.node_id not in anomalous, n.hops, n.node_id))
    return GraphContext(node_id=node_id, neighbours=keep[:MAX_NEIGHBOURS], affected_slices=slices)


def build_context(
    incident: Incident, engine: DetectionEngine, kb: KnowledgeBase
) -> DiagnosisContext:
    loc = incident.localisation
    node_id = loc.top if loc and loc.top else incident.node_id
    graph = engine.graph
    anomalous = list(loc.anomalous_nodes) if loc else [incident.node_id]
    slices = sorted({graph.slices[n] for n in anomalous} | {graph.slices[node_id]})
    abnormal = engine.node_evidence(node_id)
    node_type = graph.types[node_id]
    ctx_graph = compact_graph(engine, node_id, anomalous, slices)
    ctx_graph.metric_relationships = [
        MetricRelationship(
            cause_metric=a, effect_metric=b, strength=round(min(1.0, min(abs(za), abs(zb)) / 10), 2)
        )
        for a, b in METRIC_PRIORS
        if (za := _z(abnormal, a)) >= 3 and abs(zb := _z(abnormal, b)) >= 3
    ]
    top = loc.ranked[0] if loc and loc.ranked else None
    pred = engine.latest.get(node_id) or incident.prediction
    query = query_text(node_type, abnormal)
    ranked = kb.search(query, len(kb.incidents))
    best: dict[FaultType, float] = {}
    for inc, m in ranked:
        best[inc.fault_type] = max(best.get(inc.fault_type, 0.0), m)
    return DiagnosisContext(
        incident_id=incident.id,
        node_id=node_id,
        detected_node=incident.node_id,
        node_type=node_type,
        slice_id=graph.slices[node_id],
        mechanism=pred.mechanism if pred else None,
        risk_score=max(incident.peak_score or 0.0, pred.score if pred else 0.0),
        localisation_score=top.score if top else 0.0,
        localisation_evidence=list(top.evidence) if top else [],
        alert_message=incident.alerts[0].message if incident.alerts else "",
        abnormal=abnormal,
        graph=ctx_graph,
        retrieved=ranked[:3],
        query=query,
        kb_best_by_fault=best,
    )


def _z(abnormal: list[MetricChange], name: str) -> float:
    m = next((x for x in abnormal if x.metric == name), None)
    return m.z if m and m.z is not None else 0.0


__all__ = ["DiagnosisContext", "GraphNeighbour", "build_context", "query_text", "phrase"]
