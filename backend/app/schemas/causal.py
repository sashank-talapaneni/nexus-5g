from datetime import datetime

from pydantic import Field

from .common import ApiModel

CAUSAL_LABEL = "Plausible, not proven causal"


class CausalEdge(ApiModel):
    cause_metric: str
    effect_metric: str
    weight: float  # learned linear weight on standardised deviations (signed)
    stability: float = Field(ge=0, le=1)  # share of bootstrap resamples with the edge
    slice_votes: int = Field(ge=0)
    slices_total: int = Field(ge=0)
    in_correlation_graph: bool


class CausalRun(ApiModel):
    """One NOTEARS run: a slice, or a fault context pooled over slices."""

    name: str
    rows: int
    edges_found: int
    agrees: int  # of its edges, how many another run of the same kind also found
    edges: list[str] = Field(default_factory=list)


class CausalMethod(ApiModel):
    lambda1: float
    threshold: float
    bootstraps: int
    seed: int
    stability_level: float
    min_slice_votes: int
    forbidden: list[str]
    data: str
    rows: int


class CausalGraphResponse(ApiModel):
    available: bool
    reason: str | None = None
    label: str = CAUSAL_LABEL
    data_set: str = "simulation"  # simulation or lab
    built_at: datetime | None = None
    edges: list[CausalEdge] = Field(default_factory=list)
    unconfirmed: list[CausalEdge] = Field(default_factory=list)
    slices: list[CausalRun] = Field(default_factory=list)
    contexts: list[CausalRun] = Field(default_factory=list)
    acyclic: bool = True
    agreement: int = 0  # kept edges that the correlation graph also has
    correlation_edges: int = 0
    correlation_only: list[str] = Field(default_factory=list)
    structural_distance: int | None = None  # SHD between the two graphs
    method: CausalMethod | None = None
