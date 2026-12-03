"""ORM tables. Stage 0 only defines the shape; later stages fill them (T31).

Rich objects (diagnosis, safety result...) are stored as JSON documents validated by the
Pydantic schemas on the way in and out, so the API shape stays in one place.
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class TelemetryRow(Base):
    __tablename__ = "telemetry_frames"
    __table_args__ = (UniqueConstraint("source", "node_id", "timestamp", name="uq_frame_identity"),)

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


class GroundTruthRow(Base):
    """What the simulator really injected (T26, T37). One row per injected fault."""

    __tablename__ = "ground_truth"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[str] = mapped_column(String(64), index=True)
    fault_type: Mapped[str] = mapped_column(String(32))
    node_id: Mapped[str] = mapped_column(String(32))
    injected_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    seed: Mapped[int] = mapped_column(Integer)
    document: Mapped[dict] = mapped_column(JSON)  # full GroundTruth schema


class TopologyRow(Base):
    __tablename__ = "topology"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    document: Mapped[dict] = mapped_column(JSON)


class DiagnosisRow(Base):
    __tablename__ = "diagnoses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    provider: Mapped[str] = mapped_column(String(16))
    document: Mapped[dict] = mapped_column(JSON)


class IngestionRejectRow(Base):
    """Frames that failed validation, with the reason. Never silently dropped."""

    __tablename__ = "ingestion_rejects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(32))
    node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(String(512))
    raw: Mapped[dict] = mapped_column(JSON)


class GraphNodeRow(Base):
    """Property graph node (topology store, Stage 2)."""

    __tablename__ = "graph_nodes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(16))
    slice_id: Mapped[str] = mapped_column(String(32))
    props: Mapped[dict] = mapped_column(JSON)


class GraphEdgeRow(Base):
    __tablename__ = "graph_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id"), index=True)
    target: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    directed: Mapped[bool] = mapped_column(Boolean)  # false for symmetric router fabric links
    props: Mapped[dict] = mapped_column(JSON)


class AuditDecisionRow(Base):
    """Append-only record of every remediation decision (Stage 3). Never updated or deleted."""

    __tablename__ = "audit_decisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # AUD-0001
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id"), index=True)
    fault_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    node_id: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(16), index=True)
    document: Mapped[dict] = mapped_column(JSON)  # full AuditDecision schema


class UploadRow(Base):
    """One accepted upload (telemetry or topology). Rejected files are never recorded here."""

    __tablename__ = "uploads"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # UPL-xxxxxxxx
    kind: Mapped[str] = mapped_column(String(16), index=True)
    filename: Mapped[str] = mapped_column(String(128))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    rows: Mapped[int] = mapped_column(Integer)
    nodes: Mapped[int] = mapped_column(Integer)
    first_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    document: Mapped[dict] = mapped_column(JSON)


class KgNodeRow(Base):
    """Incident knowledge graph node (GraphRAG, T84). Rebuilt from versioned config at start."""

    __tablename__ = "kg_nodes"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(200))
    attrs: Mapped[dict] = mapped_column(JSON)


class KgEdgeRow(Base):
    __tablename__ = "kg_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    src: Mapped[str] = mapped_column(ForeignKey("kg_nodes.id"), index=True)
    dst: Mapped[str] = mapped_column(ForeignKey("kg_nodes.id"))
    kind: Mapped[str] = mapped_column(String(24))
