"""Repository helpers. Timestamps are stored as naive UTC and returned as aware UTC (T30)."""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .config_loader import Topology
from .models import (
    AlertRow,
    AuditDecisionRow,
    AuditRow,
    DiagnosisRow,
    GroundTruthRow,
    IncidentRow,
    IngestionRejectRow,
    TelemetryRow,
    TopologyRow,
)
from .schemas.alert import Alert
from .schemas.audit import AuditDecision, AuditEvent
from .schemas.common import utcnow
from .schemas.incident import Incident
from .schemas.simulation import GroundTruth
from .schemas.telemetry import TelemetryFrame


def to_db_time(ts: datetime) -> datetime:
    return ts.astimezone(UTC).replace(tzinfo=None)


def from_db_time(ts: datetime) -> datetime:
    return ts.replace(tzinfo=UTC)


# ---- telemetry --------------------------------------------------------------------------
def frame_to_row(f: TelemetryFrame) -> TelemetryRow:
    return TelemetryRow(
        timestamp=to_db_time(f.timestamp),
        slice_id=f.slice_id,
        node_id=f.node_id,
        node_type=f.node_type.value,
        source=f.source.value,
        metrics=f.metrics.model_dump(mode="json"),
        fault_label=f.fault_label,
        fault_type=f.fault_type.value if f.fault_type else None,
        scenario_id=f.scenario_id,
    )


def row_to_frame(r: TelemetryRow) -> TelemetryFrame:
    return TelemetryFrame.model_validate(
        {
            "timestamp": from_db_time(r.timestamp),
            "slice_id": r.slice_id,
            "node_id": r.node_id,
            "node_type": r.node_type,
            "source": r.source,
            "metrics": r.metrics,
            "fault_label": r.fault_label,
            "fault_type": r.fault_type,
            "scenario_id": r.scenario_id,
        }
    )


def save_frames(session: Session, frames: list[TelemetryFrame]) -> None:
    session.add_all([frame_to_row(f) for f in frames])
    session.commit()


def existing_identities(
    session: Session, source: str, timestamps: set[datetime]
) -> set[tuple[str, datetime]]:
    """(node_id, timestamp) pairs already stored, for duplicate detection."""
    if not timestamps:
        return set()
    stmt = select(TelemetryRow.node_id, TelemetryRow.timestamp).where(
        TelemetryRow.source == source,
        TelemetryRow.timestamp.in_([to_db_time(t) for t in timestamps]),
    )
    return {(n, from_db_time(t)) for n, t in session.execute(stmt)}


def query_frames(
    session: Session,
    *,
    node: str | None = None,
    slice_id: str | None = None,
    source: str | None = None,
    since: datetime | None = None,  # strictly after
    until: datetime | None = None,  # up to and including
    limit: int = 500,
) -> tuple[list[TelemetryFrame], bool]:
    """Frames in time order. Without `since`, returns the most recent `limit` frames."""
    stmt = select(TelemetryRow)
    if node:
        stmt = stmt.where(TelemetryRow.node_id == node)
    if slice_id:
        stmt = stmt.where(TelemetryRow.slice_id == slice_id)
    if source:
        stmt = stmt.where(TelemetryRow.source == source)
    if since:
        stmt = stmt.where(TelemetryRow.timestamp > to_db_time(since))
    if until:
        stmt = stmt.where(TelemetryRow.timestamp <= to_db_time(until))
    if since:
        stmt = stmt.order_by(TelemetryRow.timestamp, TelemetryRow.id).limit(limit + 1)
        rows = list(session.scalars(stmt))
    else:
        stmt = stmt.order_by(TelemetryRow.timestamp.desc(), TelemetryRow.id.desc()).limit(limit + 1)
        rows = list(session.scalars(stmt))[::-1]
    truncated = len(rows) > limit
    if truncated:
        rows = rows[1:] if not since else rows[:limit]
    return [row_to_frame(r) for r in rows], truncated


def recent_ticks(session: Session, source: str, ticks: int) -> list[TelemetryFrame]:
    """All frames of the latest `ticks` distinct timestamps for a source."""
    stamps = list(
        session.scalars(
            select(TelemetryRow.timestamp)
            .where(TelemetryRow.source == source)
            .group_by(TelemetryRow.timestamp)
            .order_by(TelemetryRow.timestamp.desc())
            .limit(ticks)
        )
    )
    if not stamps:
        return []
    rows = session.scalars(
        select(TelemetryRow)
        .where(TelemetryRow.source == source, TelemetryRow.timestamp >= min(stamps))
        .order_by(TelemetryRow.timestamp, TelemetryRow.id)
    )
    return [row_to_frame(r) for r in rows]


def latest_timestamp(session: Session, source: str) -> datetime | None:
    ts = session.scalar(
        select(func.max(TelemetryRow.timestamp)).where(TelemetryRow.source == source)
    )
    return from_db_time(ts) if ts else None


def count_frames(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(TelemetryRow)) or 0


# ---- ground truth -----------------------------------------------------------------------
def save_ground_truth(session: Session, gt: GroundTruth) -> GroundTruth:
    row = GroundTruthRow(
        scenario_id=gt.scenario_id,
        fault_type=gt.fault_type.value,
        node_id=gt.node_id,
        injected_at=to_db_time(gt.injected_at),
        cleared_at=to_db_time(gt.cleared_at) if gt.cleared_at else None,
        seed=gt.seed,
        document=gt.model_dump(mode="json"),
    )
    session.add(row)
    session.commit()
    gt.id = row.id
    row.document = gt.model_dump(mode="json")
    session.commit()
    return gt


def mark_ground_truth_cleared(session: Session, gt: GroundTruth) -> None:
    if gt.id is None:
        return
    session.execute(
        update(GroundTruthRow)
        .where(GroundTruthRow.id == gt.id)
        .values(
            cleared_at=to_db_time(gt.cleared_at) if gt.cleared_at else None,
            document=gt.model_dump(mode="json"),
        )
    )
    session.commit()


def list_ground_truth(session: Session, scenario_id: str | None = None) -> list[GroundTruth]:
    stmt = select(GroundTruthRow).order_by(GroundTruthRow.id)
    if scenario_id:
        stmt = stmt.where(GroundTruthRow.scenario_id == scenario_id)
    return [GroundTruth.model_validate(r.document) for r in session.scalars(stmt)]


# ---- topology, rejects ------------------------------------------------------------------
def save_topology(session: Session, topo: Topology, now: datetime) -> None:
    session.execute(delete(TopologyRow).where(TopologyRow.version == topo.version))
    session.add(
        TopologyRow(
            version=topo.version, updated_at=to_db_time(now), document=topo.model_dump(mode="json")
        )
    )
    session.commit()


def load_stored_topology(session: Session) -> Topology | None:
    row = session.scalar(select(TopologyRow).order_by(TopologyRow.version.desc()).limit(1))
    return Topology.model_validate(row.document) if row else None


def save_reject(
    session: Session, *, source: str, node_id: str | None, reason: str, raw: dict, now: datetime
) -> None:
    session.add(
        IngestionRejectRow(
            received_at=to_db_time(now),
            source=source,
            node_id=node_id[:64] if node_id else None,
            reason=reason[:512],
            raw=raw,
        )
    )
    session.commit()


def reject_counts(session: Session) -> dict[str, int]:
    """Stored rejected frames per source."""
    stmt = select(IngestionRejectRow.source, func.count()).group_by(IngestionRejectRow.source)
    return {source: int(n) for source, n in session.execute(stmt)}


def list_rejects(session: Session, limit: int = 100) -> list[IngestionRejectRow]:
    return list(
        session.scalars(
            select(IngestionRejectRow).order_by(IngestionRejectRow.id.desc()).limit(limit)
        )
    )


# ---- alerts and incidents (documents validated by the Pydantic schemas) --------------------
def save_incident(session: Session, inc: Incident) -> None:
    doc = inc.model_dump(mode="json")
    row = session.get(IncidentRow, inc.id)
    values = {
        "status": inc.status.value,
        "node_id": inc.node_id,
        "source": inc.source.value,
        "opened_at": to_db_time(inc.opened_at),
        "closed_at": to_db_time(inc.closed_at) if inc.closed_at else None,
        "document": doc,
    }
    if row is None:
        session.add(IncidentRow(id=inc.id, **values))
    else:
        for k, v in values.items():
            setattr(row, k, v)
    session.flush()
    for a in inc.alerts:
        save_alert(session, a)
    session.commit()


def save_alert(session: Session, alert: Alert) -> None:
    doc = alert.model_dump(mode="json")
    row = session.get(AlertRow, alert.id)
    values = {
        "timestamp": to_db_time(alert.timestamp),
        "node_id": alert.node_id,
        "severity": alert.severity.value,
        "score": alert.score,
        "incident_id": alert.incident_id,
        "document": doc,
    }
    if row is None:
        session.add(AlertRow(id=alert.id, **values))
    else:
        for k, v in values.items():
            setattr(row, k, v)


def list_incidents(
    session: Session, *, status: str | None = None, node: str | None = None, limit: int = 100
) -> list[Incident]:
    stmt = select(IncidentRow).order_by(IncidentRow.id.desc())
    if status:
        stmt = stmt.where(IncidentRow.status == status)
    if node:
        stmt = stmt.where(IncidentRow.node_id == node)
    return [Incident.model_validate(r.document) for r in session.scalars(stmt.limit(limit))]


def get_incident(session: Session, incident_id: str) -> Incident | None:
    row = session.get(IncidentRow, incident_id)
    return Incident.model_validate(row.document) if row else None


def list_alerts(session: Session, *, limit: int = 100, node: str | None = None) -> list[Alert]:
    stmt = select(AlertRow).order_by(AlertRow.timestamp.desc(), AlertRow.id.desc())
    if node:
        stmt = stmt.where(AlertRow.node_id == node)
    return [Alert.model_validate(r.document) for r in session.scalars(stmt.limit(limit))]


def max_numbers(session: Session) -> tuple[int, int]:
    """Highest numeric part of stored alert ids (ALT-00007) and incident ids (INC-003)."""
    alert_ids = list(session.scalars(select(AlertRow.id)))
    incident_ids = list(session.scalars(select(IncidentRow.id)))

    def top(ids: list[str]) -> int:
        nums = [int(i.split("-")[1]) for i in ids if "-" in i and i.split("-")[1].isdigit()]
        return max(nums, default=0)

    return top(alert_ids), top(incident_ids)


def live_incidents(session: Session) -> list[Incident]:
    terminal = ("resolved", "closed")
    rows = session.scalars(select(IncidentRow).where(IncidentRow.status.notin_(terminal)))
    return [Incident.model_validate(r.document) for r in rows]


# ---- audit trail (append-only) ---------------------------------------------------------------
def save_audit(
    session: Session, incident: Incident, decision: AuditDecision | None, events: list[AuditEvent]
) -> None:
    """Persist the incident, its diagnosis, audit events and (if any) the decision in one commit."""
    save_incident(session, incident)
    if incident.diagnosis is not None:
        session.add(
            DiagnosisRow(
                incident_id=incident.id,
                created_at=to_db_time(decision.timestamp if decision else utcnow()),
                provider=incident.diagnosis.provider.value,
                document=incident.diagnosis.model_dump(mode="json"),
            )
        )
    for ev in events:
        session.add(
            AuditRow(
                id=ev.id,
                timestamp=to_db_time(ev.timestamp),
                incident_id=ev.incident_id,
                event_type=ev.event_type.value,
                document=ev.model_dump(mode="json"),
            )
        )
    if decision is not None:
        session.add(
            AuditDecisionRow(
                id=decision.id,
                timestamp=to_db_time(decision.timestamp),
                incident_id=decision.incident_id,
                fault_type=decision.fault_type.value if decision.fault_type else None,
                node_id=decision.node_id,
                action=decision.action.value,
                decision=decision.decision.value,
                document=decision.model_dump(mode="json"),
            )
        )
    session.commit()


def list_decisions(
    session: Session,
    *,
    incident_id: str | None = None,
    decision: str | None = None,
    limit: int = 200,
) -> list[AuditDecision]:
    stmt = select(AuditDecisionRow).order_by(
        AuditDecisionRow.timestamp.desc(), AuditDecisionRow.id.desc()
    )
    if incident_id:
        stmt = stmt.where(AuditDecisionRow.incident_id == incident_id)
    if decision:
        stmt = stmt.where(AuditDecisionRow.decision == decision)
    return [AuditDecision.model_validate(r.document) for r in session.scalars(stmt.limit(limit))]


def list_audit_events(
    session: Session, *, incident_id: str | None = None, limit: int = 500
) -> list[AuditEvent]:
    stmt = select(AuditRow).order_by(AuditRow.timestamp.desc(), AuditRow.id.desc())
    if incident_id:
        stmt = stmt.where(AuditRow.incident_id == incident_id)
    return [AuditEvent.model_validate(r.document) for r in session.scalars(stmt.limit(limit))]


def max_audit_numbers(session: Session) -> tuple[int, int]:
    """Highest numeric part of stored decision ids (AUD-0007) and event ids (EVT-000012)."""

    def top(ids: list[str]) -> int:
        nums = [int(i.split("-")[1]) for i in ids if "-" in i and i.split("-")[1].isdigit()]
        return max(nums, default=0)

    return (
        top(list(session.scalars(select(AuditDecisionRow.id)))),
        top(list(session.scalars(select(AuditRow.id)))),
    )
