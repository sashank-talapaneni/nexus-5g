from typing import Literal

from pydantic import Field

from .common import ApiModel, IncidentIdStr
from .enums import ActionName, RiskClass, SafetyDecision


class SafetyCheck(ApiModel):
    name: str
    value: float | str | bool
    limit: float | str | bool
    passed: bool
    reason: str


class SafetyResult(ApiModel):
    incident_id: IncidentIdStr
    action: ActionName
    decision: SafetyDecision
    checks: list[SafetyCheck]
    failed_checks: list[str] = Field(default_factory=list)
    summary: str


class ActionSimulation(ApiModel):
    incident_id: IncidentIdStr
    action: ActionName
    before: dict[str, float | None]
    after: dict[str, float | None]
    assumptions: list[str]
    risk: RiskClass
    # Remediation is simulated only; the type makes any other value invalid.
    simulated: Literal[True] = True
