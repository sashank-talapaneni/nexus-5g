"""GraphRAG context and the evidence handed to the reasoner (Stage 10, T84)."""

from typing import Literal

from pydantic import Field

from .common import ApiModel

KgKind = Literal["incident", "fault", "component", "symptom", "action", "node"]


class KgNode(ApiModel):
    id: str  # e.g. "incident:KB-001", "symptom:latency_ms:up"
    kind: KgKind
    label: str
    similarity: float | None = Field(default=None, ge=0, le=1)  # seed incidents only
    origin: str | None = None  # incidents: "knowledge base" or "lab"
    observed: bool = False  # symptom seen now


class KgEdge(ApiModel):
    src: str
    dst: str
    kind: str  # has_symptom, on_component, is_fault, leads_to, resolved_by, depends_on


class RetrievedIncident(ApiModel):
    id: str
    title: str
    fault_type: str
    similarity: float = Field(ge=0, le=1)
    seed: bool  # found by similarity; false = reached by graph expansion
    symptoms: list[str] = Field(default_factory=list)  # all abnormal symptoms it had
    shared_symptoms: list[str] = Field(default_factory=list)
    corrective_action: str | None = None
    action: str | None = None
    origin: str = "knowledge base"


class RetrievedContext(ApiModel):
    observed_symptoms: list[str] = Field(default_factory=list)
    incidents: list[RetrievedIncident] = Field(default_factory=list)
    neighbourhood: list[str] = Field(default_factory=list)  # topology nodes in the context
    nodes: list[KgNode] = Field(default_factory=list)
    edges: list[KgEdge] = Field(default_factory=list)
    graph_incidents: int = 0  # size of the incident graph searched


class EvidenceItem(ApiModel):
    id: str  # E1, E2, ...
    kind: Literal["metric", "causal", "incident", "topology"]
    text: str
    used: Literal["yes", "weak", "no"] = "no"
