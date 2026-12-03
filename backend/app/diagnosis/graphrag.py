"""GraphRAG over the incident knowledge graph (T84).

Nodes: historical incidents (the knowledge base and real lab sessions), fault types, component
types, symptom patterns (a metric and the direction it moved), corrective actions and the live
topology. Edges: incident has_symptom / is_fault / on_component / resolved_by, fault leads_to
symptom, fault resolved_by action, node depends_on node.

Retrieval: symptom-pattern embedding similarity picks seed incidents, a bounded expansion adds their
symptoms, fault, actions and a few further incidents of the same fault that share observed
symptoms, and the topology neighbourhood of the suspect node is attached.

Lab incidents come only from train, validation and calibration sessions. Test sessions and the
benchmark's simulated incidents are never in the graph.
"""

import json
import re
from pathlib import Path

import networkx as nx
import numpy as np
from pydantic import Field
from sqlalchemy.orm import Session

from ..config_loader import Topology, load_topology
from ..models import KgEdgeRow, KgNodeRow
from ..schemas.common import ApiModel
from ..schemas.enums import ActionName, FaultType, NodeType
from ..schemas.rag import KgEdge, KgNode, RetrievedContext, RetrievedIncident
from ..settings import get_settings
from .kb import KbIncident, load_kb

SEEDS = 3
EXPANSION = 2  # further incidents reached through shared symptoms
MIN_SHARED = 2
HELD_OUT_SPLITS = {"test"}

LABEL = {
    "cpu": "CPU",
    "memory": "Memory",
    "latency_ms": "Latency",
    "packet_loss": "Packet loss",
    "throughput_mbps": "Throughput",
    "prb_utilization": "PRB utilization",
}
_SYMPTOM_PATTERNS = (
    (r"\blatency\b", "latency_ms"),
    (r"\bpacket loss\b", "packet_loss"),
    (r"\bthroughput\b", "throughput_mbps"),
    (r"\bprb\b", "prb_utilization"),
    (r"\bcpu\b", "cpu"),
    (r"\bmemory\b", "memory"),
)


def parse_symptom(text: str) -> tuple[str, str] | None:
    """(metric, 'up' or 'down') from a knowledge-base phrase; None for 'normal' or free text."""
    t = text.lower()
    if "normal" in t:
        return None
    for pattern, metric in _SYMPTOM_PATTERNS:
        if re.search(pattern, t):
            if re.search(r"\b(low|down)\b", t):
                return metric, "down"
            if re.search(r"\b(high|up)\b", t):
                return metric, "up"
    return None


METRICS = tuple(LABEL)
STATES = ("up", "down", "normal")
COMPONENTS = ("gnb", "router", "upf", "app")
NORMAL_WEIGHT, VERY_WEIGHT, COMPONENT_WEIGHT = 0.4, 0.5, 0.5


def embed_signature(text: str) -> np.ndarray:
    """A symptom-pattern embedding: one dimension per (metric, state), one per (metric, very) and
    one per component type, L2-normalised. Word overlap cannot make "packet loss normal" look like
    "packet loss very high", which a bag-of-words vector does."""
    vec = np.zeros(len(METRICS) * (len(STATES) + 1) + len(COMPONENTS))
    for phrase in text.lower().replace("_", " ").split("."):
        phrase = phrase.strip()
        if phrase.startswith("component "):
            kind = phrase.removeprefix("component ")
            if kind in COMPONENTS:
                vec[len(METRICS) * 4 + COMPONENTS.index(kind)] = COMPONENT_WEIGHT
            continue
        metric = next((m for p, m in _SYMPTOM_PATTERNS if re.search(p, phrase)), None)
        if metric is None:
            continue
        i = METRICS.index(metric) * 4
        parsed = parse_symptom(phrase)
        if parsed is None:
            if "normal" in phrase:
                vec[i + STATES.index("normal")] = NORMAL_WEIGHT
            continue
        vec[i + STATES.index(parsed[1])] = 1.0
        if "very" in phrase:
            vec[i + 3] = VERY_WEIGHT
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


def symptom_label(metric: str, direction: str) -> str:
    return f"{LABEL.get(metric, metric)} {direction}"


class LabIncident(ApiModel):
    """A real fault injected into the lab, with ground truth. No action was ever executed."""

    id: str
    title: str
    fault_type: FaultType
    component_types: list[NodeType]
    symptoms: list[str]
    node_id: str
    session: str
    split: str
    severity: float
    description: str = "Real fault injected into the Open5GS lab; ground truth known."


class LabIncidentFile(ApiModel):
    version: int
    note: str
    incidents: list[LabIncident] = Field(default_factory=list)


def load_lab_incidents(path: Path | None = None) -> list[LabIncident]:
    path = path or get_settings().config_dir / "lab_incidents.json"
    if not path.is_file():
        return []
    incidents = LabIncidentFile.model_validate(json.loads(path.read_text("utf-8"))).incidents
    held_out = [i.id for i in incidents if i.split in HELD_OUT_SPLITS]
    if held_out:
        raise ValueError(f"held-out lab sessions must not be in the knowledge graph: {held_out}")
    return incidents


def build_graph(
    kb: list[KbIncident], lab: list[LabIncident], topology: Topology
) -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()

    def node(node_id: str, kind: str, label: str, **attrs) -> str:
        if node_id not in g:
            g.add_node(node_id, kind=kind, label=label, **attrs)
        return node_id

    def edge(a: str, b: str, kind: str) -> None:
        if not g.has_edge(a, b, key=kind):
            g.add_edge(a, b, key=kind)

    for inc in [*kb, *lab]:
        is_lab = isinstance(inc, LabIncident)
        action: ActionName | None = None if is_lab else inc.action
        symptoms = sorted({p for s in inc.symptoms if (p := parse_symptom(s))})
        # both kinds are indexed on the same structured text, the vocabulary the query uses, so a
        # long write-up does not score lower than a terse lab record
        text = ". ".join([*(f"component {c.value}" for c in inc.component_types), *inc.symptoms])
        me = node(
            f"incident:{inc.id}",
            "incident",
            inc.title,
            origin="lab" if is_lab else "knowledge base",
            incident_id=inc.id,
            fault=inc.fault_type.value,
            symptoms=[f"{m}:{d}" for m, d in symptoms],
            text=text,
            action=action.value if action else None,
            corrective_action=None if is_lab else inc.corrective_action,
        )
        fault = node(f"fault:{inc.fault_type.value}", "fault", inc.fault_type.value)
        edge(me, fault, "is_fault")
        for c in inc.component_types:
            edge(me, node(f"component:{c.value}", "component", c.value), "on_component")
        for metric, direction in symptoms:
            s = node(f"symptom:{metric}:{direction}", "symptom", symptom_label(metric, direction))
            edge(me, s, "has_symptom")
            edge(fault, s, "leads_to")
        if action:
            a = node(f"action:{action.value}", "action", action.value)
            edge(me, a, "resolved_by")
            edge(fault, a, "resolved_by")

    for n in topology.nodes:
        me = node(f"node:{n.id}", "node", n.id)
        edge(me, node(f"component:{n.type.value}", "component", n.type.value), "instance_of")
    for e in topology.edges:
        edge(f"node:{e.source}", f"node:{e.target}", "depends_on")
    return g


# ---- persistence ------------------------------------------------------------------------------
def save_graph(session: Session, g: nx.MultiDiGraph) -> None:
    """Replace the stored graph; it is derived from versioned config, so nothing is lost."""
    session.query(KgEdgeRow).delete()
    session.query(KgNodeRow).delete()
    for node_id, attrs in g.nodes(data=True):
        rest = {k: v for k, v in attrs.items() if k not in ("kind", "label")}
        session.add(
            KgNodeRow(id=node_id, kind=attrs["kind"], label=attrs["label"][:200], attrs=rest)
        )
    session.flush()
    for src, dst, kind in g.edges(keys=True):
        session.add(KgEdgeRow(src=src, dst=dst, kind=kind))
    session.commit()


def read_graph(session: Session) -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()
    for row in session.query(KgNodeRow).order_by(KgNodeRow.id):
        g.add_node(row.id, kind=row.kind, label=row.label, **row.attrs)
    for row in session.query(KgEdgeRow).order_by(KgEdgeRow.id):
        g.add_edge(row.src, row.dst, key=row.kind)
    return g


# ---- retrieval ---------------------------------------------------------------------------------
class GraphRetriever:
    def __init__(self, g: nx.MultiDiGraph) -> None:
        self.g = g
        self.incident_ids = sorted(n for n, a in g.nodes(data=True) if a["kind"] == "incident")
        self._matrix = (
            np.vstack([embed_signature(g.nodes[n]["text"]) for n in self.incident_ids])
            if self.incident_ids
            else np.zeros((0, 1))
        )

    @classmethod
    def from_config(cls, topology: Topology | None = None) -> "GraphRetriever":
        return cls(build_graph(load_kb(), load_lab_incidents(), topology or load_topology()))

    def _targets(self, node_id: str, kind: str) -> list[str]:
        return sorted(v for _, v, k in self.g.out_edges(node_id, keys=True) if k == kind)

    def retrieve(
        self,
        query: str,
        observed: list[tuple[str, str]],
        node_id: str,
        neighbourhood: list[str],
        include: list[str] | None = None,
    ) -> RetrievedContext:
        """`include`: incident ids to attach even if similarity did not pick them (the one the
        offline rules cite)."""
        if not self.incident_ids:
            return RetrievedContext(observed_symptoms=[symptom_label(*o) for o in observed])
        sims = np.clip(self._matrix @ embed_signature(query), 0.0, 1.0)
        order = sorted(
            range(len(self.incident_ids)),
            key=lambda i: (-round(float(sims[i]), 9), self.incident_ids[i]),
        )
        sim_of = {self.incident_ids[i]: float(sims[i]) for i in order}
        seen = {f"{m}:{d}" for m, d in observed}
        seeds = [self.incident_ids[i] for i in order[:SEEDS]]

        def shared(n: str) -> set[str]:
            return seen & set(self.g.nodes[n]["symptoms"])

        seed_faults = {self.g.nodes[n]["fault"] for n in seeds}
        more = sorted(
            (
                n
                for n in self.incident_ids
                if n not in seeds
                and self.g.nodes[n]["fault"] in seed_faults
                and len(shared(n)) >= MIN_SHARED
            ),
            key=lambda n: (-len(shared(n)), -sim_of[n], n),
        )[:EXPANSION]
        cited = [n for i in include or [] if (n := f"incident:{i}") in sim_of and n not in seeds]
        more = cited + [n for n in more if n not in cited]  # cited first: evidence is capped

        nodes: dict[str, KgNode] = {}
        edges: dict[tuple[str, str, str], KgEdge] = {}

        def add(n: str, **extra) -> None:
            if n not in nodes:
                a = self.g.nodes[n]
                nodes[n] = KgNode(id=n, kind=a["kind"], label=a["label"], **extra)

        def link(a: str, b: str, kind: str) -> None:
            edges[(a, b, kind)] = KgEdge(src=a, dst=b, kind=kind)

        incidents = []
        for n in seeds + more:
            a = self.g.nodes[n]
            add(n, similarity=round(sim_of[n], 3), origin=a["origin"])
            for kind in ("is_fault", "has_symptom", "resolved_by"):
                for t in self._targets(n, kind):
                    # unobserved symptoms stay out of the picture, to keep the context compact
                    if kind == "has_symptom" and t.removeprefix("symptom:") not in seen:
                        continue
                    extra = {"observed": True} if kind == "has_symptom" else {}
                    add(t, **extra)
                    link(n, t, kind)
            incidents.append(
                RetrievedIncident(
                    id=a["incident_id"],
                    title=a["label"],
                    fault_type=a["fault"],
                    similarity=round(sim_of[n], 3),
                    seed=n in seeds,
                    symptoms=[symptom_label(*s.split(":")) for s in a["symptoms"]],
                    shared_symptoms=sorted(symptom_label(*s.split(":")) for s in shared(n)),
                    corrective_action=a.get("corrective_action"),
                    action=a.get("action"),
                    origin=a["origin"],
                )
            )
        around = [node_id, *neighbourhood]
        for n in around:
            if f"node:{n}" in self.g:
                add(f"node:{n}")
        for n in around:
            for t in self._targets(f"node:{n}", "depends_on") if f"node:{n}" in self.g else []:
                if t in nodes:
                    link(f"node:{n}", t, "depends_on")
        return RetrievedContext(
            observed_symptoms=[symptom_label(*o) for o in observed],
            incidents=incidents,
            neighbourhood=neighbourhood,
            nodes=list(nodes.values()),
            edges=list(edges.values()),
            graph_incidents=len(self.incident_ids),
        )


__all__ = [
    "GraphRetriever",
    "LabIncident",
    "LabIncidentFile",
    "build_graph",
    "load_lab_incidents",
    "parse_symptom",
    "read_graph",
    "save_graph",
    "symptom_label",
]
