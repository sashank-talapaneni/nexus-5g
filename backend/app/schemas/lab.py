"""Stage 9 contracts: lab status, control and faults, real versus injected, source health."""

from typing import Literal

from pydantic import Field

from .common import ApiModel, IncidentIdStr, UtcDatetime
from .enums import DataSource
from .simulation import GroundTruth

LabAction = Literal["start", "stop", "check"]


class LabService(ApiModel):
    name: str
    up: bool


class LabSlice(ApiModel):
    slice: int
    name: str
    snssai: str
    gnb_up: bool
    registered: bool
    pdu_session: bool
    tunnel: str | None = None
    ue_address: str | None = None
    traffic_mbps: float | None = None


class LabJob(ApiModel):
    """One run of an allow-listed lab script."""

    action: LabAction
    running: bool
    started_at: UtcDatetime
    finished_at: UtcDatetime | None = None
    exit_code: int | None = None
    output: list[str] = Field(default_factory=list)  # last lines the script printed


class LabStatus(ApiModel):
    up: bool  # the lab agent inside WSL answered
    generated_at: UtcDatetime
    host: str | None = None
    detail: str | None = None  # why it is not up
    services: list[LabService] = Field(default_factory=list)
    slices: list[LabSlice] = Field(default_factory=list)
    job: LabJob | None = None


class FaultPlan(ApiModel):
    """What the injection panel says before anything is injected."""

    source: DataSource
    acting_on: str
    real: bool  # true: the commands run in the lab; false: the simulator
    description: str


class RealVsInjected(ApiModel):
    """Only for the live lab with a recorded ground truth; every value is measured or null."""

    available: bool
    source: DataSource
    source_label: str
    ground_truth: GroundTruth | None = None
    active: bool = False  # the real fault is still running
    incident_id: IncidentIdStr | None = None
    ranked_source: str | None = None
    injected_rank: int | None = None
    fault_to_alert_s: float | None = None
    alert_to_audit_s: float | None = None


class SourceHealthRow(ApiModel):
    source: DataSource
    label: str
    frames_per_min: float
    rejected: int
