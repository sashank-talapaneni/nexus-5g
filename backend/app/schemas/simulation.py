"""Simulation contract: ground truth, injection requests and responses (T26, T37)."""

from pydantic import Field

from .common import ApiModel, NodeIdStr, UtcDatetime
from .enums import FaultType


class AffectedNode(ApiModel):
    node_id: NodeIdStr
    hops: int = Field(ge=0)  # 0 is the initiating node
    factor: float = Field(ge=0)  # share of the fault's intensity that reaches this node
    delay_s: float = Field(ge=0)


class GroundTruth(ApiModel):
    """What the simulator really did. Never shown as a detection result."""

    id: int | None = None
    scenario_id: str
    fault_type: FaultType
    node_id: NodeIdStr  # initiating node
    slice_id: str
    severity: float = Field(ge=0, le=1)
    injected_at: UtcDatetime
    duration_s: float = Field(gt=0)
    ends_at: UtcDatetime
    downstream_gain: float = Field(default=1.0, gt=0)
    seed: int
    affected_nodes: list[AffectedNode] = Field(default_factory=list)
    cleared_at: UtcDatetime | None = None


class InjectRequest(ApiModel):
    fault_type: FaultType
    node_id: NodeIdStr
    severity: float = Field(default=0.7, ge=0.05, le=1.0)
    duration_s: float = Field(default=300.0, ge=10.0, le=3600.0)
    downstream_gain: float = Field(default=1.0, gt=0, le=5.0)


class InjectResponse(ApiModel):
    ground_truth: GroundTruth


class ClearResponse(ApiModel):
    cleared: int


class StepRequest(ApiModel):
    steps: int = Field(default=1, ge=1, le=500)


class StepResponse(ApiModel):
    steps: int
    latest_timestamp: UtcDatetime | None = None
