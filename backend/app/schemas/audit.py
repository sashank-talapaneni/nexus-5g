from typing import Any

from pydantic import Field

from .common import ApiModel, IncidentIdStr, UtcDatetime
from .enums import AuditEventType


class AuditEvent(ApiModel):
    id: str
    timestamp: UtcDatetime
    incident_id: IncidentIdStr | None = None
    event_type: AuditEventType
    actor: str  # "system", "offline_rules", "llm", "operator"
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
