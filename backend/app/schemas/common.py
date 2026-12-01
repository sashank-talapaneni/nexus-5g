"""Shared types: UTC timestamps (T30) and ID patterns (T13)."""

import re
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

NODE_ID_RE = re.compile(r"^(gnb|router|upf|app)_[1-9][0-9]*$")
INCIDENT_ID_RE = re.compile(r"^INC-[0-9]{3,}$")
SCENARIO_ID_RE = re.compile(r"^SCN-[a-z0-9_]+-[0-9]+$")


def _require_utc(v: datetime) -> datetime:
    if v.tzinfo is None or v.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware UTC (ISO 8601 with Z)")
    return v.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_require_utc)]


def _check_node_id(v: str) -> str:
    if not NODE_ID_RE.match(v):
        raise ValueError(f"node id {v!r} must look like 'upf_1' (T13)")
    return v


def _check_incident_id(v: str) -> str:
    if not INCIDENT_ID_RE.match(v):
        raise ValueError(f"incident id {v!r} must look like 'INC-001' (T13)")
    return v


NodeIdStr = Annotated[str, AfterValidator(_check_node_id)]
IncidentIdStr = Annotated[str, AfterValidator(_check_incident_id)]


class ApiModel(BaseModel):
    """Base for all contract models: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


def utcnow() -> datetime:
    return datetime.now(UTC)
