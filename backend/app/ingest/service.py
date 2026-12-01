"""Ingestion: validate, de-duplicate, persist good frames, store rejects with a reason."""

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from .. import storage
from ..config_loader import Topology
from ..schemas.common import utcnow
from ..schemas.telemetry import TelemetryFrame
from .validator import validate_raw

log = logging.getLogger("nexus.ingest")


@dataclass
class Rejected:
    reason: str
    raw: Any


@dataclass
class IngestResult:
    accepted: list[TelemetryFrame] = field(default_factory=list)
    rejected: list[Rejected] = field(default_factory=list)


class IngestionService:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        topology: Topology,
        *,
        source: str,
        max_future_s: float | None = None,
    ) -> None:
        self._session_factory = session_factory
        self.topology = topology
        self.source = source
        self.max_future_s = max_future_s
        self.accepted_total = 0
        self.rejected_total = 0
        self.reject_reasons: Counter[str] = Counter()

    def ingest(self, raws: list[Any], now: datetime | None = None) -> IngestResult:
        now = now or utcnow()
        result = IngestResult()
        seen: set[tuple[str, datetime]] = set()
        for raw in raws:
            v = validate_raw(raw, self.topology, now=now, max_future_s=self.max_future_s)
            if v.frame is None:
                result.rejected.append(Rejected(v.reason or "invalid frame", raw))
                continue
            key = (v.frame.node_id, v.frame.timestamp)
            if key in seen:
                result.rejected.append(Rejected("duplicate frame in batch", raw))
                continue
            seen.add(key)
            result.accepted.append(v.frame)

        with self._session_factory() as session:
            if result.accepted:
                stamps = {f.timestamp for f in result.accepted}
                existing = storage.existing_identities(session, self.source, stamps)
                fresh: list[TelemetryFrame] = []
                for f in result.accepted:
                    if (f.node_id, f.timestamp) in existing:
                        result.rejected.append(
                            Rejected("duplicate frame already stored", f.model_dump(mode="json"))
                        )
                    else:
                        fresh.append(f)
                result.accepted = fresh
                if fresh:
                    storage.save_frames(session, fresh)
            for r in result.rejected:
                raw = r.raw if isinstance(r.raw, dict) else {"value": repr(r.raw)}
                node = raw.get("node_id") if isinstance(raw.get("node_id"), str) else None
                storage.save_reject(
                    session, source=self.source, node_id=node, reason=r.reason, raw=raw, now=now
                )

        self.accepted_total += len(result.accepted)
        self.rejected_total += len(result.rejected)
        for r in result.rejected:
            self.reject_reasons[r.reason.split(";")[0][:80]] += 1
            log.warning("rejected frame: %s", r.reason)
        return result
