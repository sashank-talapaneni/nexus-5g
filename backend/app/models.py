"""ORM tables. Stage 0 only defines the shape; later stages fill them (T31).

Rich objects (diagnosis, safety result...) are stored as JSON documents validated by the
Pydantic schemas on the way in and out, so the API shape stays in one place.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class TelemetryRow(Base):
    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)  # stored as UTC
    slice_id: Mapped[str] = mapped_column(String(32))
    node_id: Mapped[str] = mapped_column(String(32), index=True)
    node_type: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(32), index=True)
    metrics: Mapped[dict] = mapped_column(JSON)  # {name: {value, quality}}
    fault_label: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    fault_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    scenario_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class IncidentRow(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # INC-001
    status: Mapped[str] = mapped_column(String(16))
    node_id: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32))
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    document: Mapped[dict] = mapped_column(JSON)  # full Incident schema


class AlertRow(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    node_id: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    score: Mapped[float] = mapped_column(Float)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    document: Mapped[dict] = mapped_column(JSON)


class AuditRow(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(32))
    document: Mapped[dict] = mapped_column(JSON)
