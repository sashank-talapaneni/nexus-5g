from typing import Any, Literal

from pydantic import Field

from .common import ApiModel, IncidentIdStr, UtcDatetime
from .diagnosis import Diagnosis
from .enums import ActionName, AuditEventType, FaultType, Mechanism, SafetyDecision
from .safety import ActionSimulation, SafetyCheck


class AuditEvent(ApiModel):
    id: str
    timestamp: UtcDatetime
    incident_id: IncidentIdStr | None = None
    event_type: AuditEventType
    actor: str  # "system", "offline_rules", "llm", "operator"
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class AuditDecision(ApiModel):
    """One remediation decision, kept forever (append-only). Never edited after it is written."""

    id: str  # AUD-0001
    timestamp: UtcDatetime
    incident_id: IncidentIdStr
    fault_type: FaultType | None = None
    node_id: str
    mechanism: Mechanism | None = None  # how the risk score behind the incident was produced
    diagnosis_label: str  # "Offline rules" or "LLM"
    action: ActionName
    decision: SafetyDecision
    reason: str
    failed_checks: list[str] = Field(default_factory=list)
    constraints: list[SafetyCheck]
    diagnosis: Diagnosis
    simulation: ActionSimulation | None = None  # only when permitted; always simulated
    source: str = "simulation"
    # T95: "provisional" is an early diagnosis on which nothing was done; "confirmed" is the
    # re-check that follows it (`amends` names the provisional record, `changes` what differs)
    stage: Literal["single", "provisional", "confirmed"] = "single"
    amends: str | None = None
    changes: str | None = None
