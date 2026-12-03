from pydantic import Field

from .common import ApiModel, NodeIdStr
from .enums import NodeType


class GraphNeighbour(ApiModel):
    node_id: NodeIdStr
    node_type: NodeType
    relationship: str  # e.g. "upstream", "downstream", "shared router fabric"
    hops: int = Field(ge=1)
    risk: float | None = Field(default=None, ge=0, le=1)
    path: list[NodeIdStr] = Field(default_factory=list)  # dependency path from the centre node


class MetricRelationship(ApiModel):
    cause_metric: str
    effect_metric: str
    strength: float = Field(ge=0, le=1)
    note: str = "plausible relationship"  # never "causal proof" (T17)
    # Additive Stage 4 fields: cross-slice edge voting
    slice_votes: int = Field(default=0, ge=0)
    slices_total: int = Field(default=0, ge=0)
    # Additive Stage 10 fields: the signed NOTEARS weight and its bootstrap stability
    weight: float | None = None
    stability: float | None = Field(default=None, ge=0, le=1)


class GraphContext(ApiModel):
    node_id: NodeIdStr
    neighbours: list[GraphNeighbour] = Field(default_factory=list)
    affected_slices: list[str] = Field(default_factory=list)
    metric_relationships: list[MetricRelationship] = Field(default_factory=list)
