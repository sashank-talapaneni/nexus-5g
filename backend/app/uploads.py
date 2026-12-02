"""Upload ingestion for telemetry (CSV or JSON) and an optional topology file (T28).

Rules: at most 10 MB; the file is parsed as data only (csv and json modules, never evaluated or
executed); every row is validated with the same validator as live ingestion plus unit checks; the
whole file is accepted or rejected, so an invalid file stores nothing. Accepted telemetry is stored
with source "upload" and shown as "Uploaded data". It never enters the live stream.
"""

import csv
import hashlib
import io
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import storage
from .config_loader import Topology
from .ingest.validator import CANONICAL_UNITS, validate_raw
from .models import UploadRow
from .schemas.common import utcnow
from .schemas.enums import DataSource, MetricQuality
from .schemas.stage5 import UploadErrorItem, UploadRecord, UploadResult
from .sim.baseline import METRIC_NAMES

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 200_000
MAX_NODES = 200
MAX_ERRORS_SHOWN = 20
REQUIRED_COLUMNS = ["timestamp", "node_id"]
OPTIONAL_COLUMNS = ["slice_id", "node_type"]
UNIT_SUFFIX = "_unit"
TELEMETRY_COLUMNS = (
    REQUIRED_COLUMNS
    + OPTIONAL_COLUMNS
    + list(METRIC_NAMES)
    + [m + UNIT_SUFFIX for m in METRIC_NAMES]
)
FRAME_KEYS = {"timestamp", "node_id", "slice_id", "node_type", "source", "metrics", "units"}
JSON_TOP_KEYS = {"frames", "units"}
FILENAME_OK = re.compile(r"[^A-Za-z0-9._ -]")


def sanitize_filename(name: str | None) -> str:
    base = (name or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    base = FILENAME_OK.sub("_", base).strip(" .")[:100]
    return base or "upload"


def _short(value: Any, n: int = 60) -> str:
    text = str(value).replace("\n", " ").replace("\r", " ")
    return text if len(text) <= n else text[: n - 1] + "…"


@dataclass
class Findings:
    items: list[UploadErrorItem] = field(default_factory=list)
    count: int = 0

    def add(self, where: str, message: str) -> None:
        self.count += 1
        if len(self.items) < MAX_ERRORS_SHOWN:
            self.items.append(UploadErrorItem(where=where, message=message))


def decode_text(data: bytes, f: Findings) -> str | None:
    if not data:
        f.add("file", "The file is empty.")
        return None
    if b"\x00" in data:
        f.add("file", "The file contains binary data. Upload a plain-text CSV or JSON file.")
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        f.add("file", "The file is not valid UTF-8 text. Save it as UTF-8 and try again.")
        return None


def parse_csv(text: str, f: Findings) -> list[dict[str, Any]]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        f.add("file", "The CSV has no header row.")
        return []
    except csv.Error as exc:
        f.add("row 1", f"The CSV could not be read: {_short(exc)}")
        return []
    unknown = [h for h in header if h not in TELEMETRY_COLUMNS]
    if unknown:
        f.add("header", f"Unknown columns {[_short(u, 30) for u in unknown[:6]]}.")
    if len(set(header)) != len(header):
        f.add("header", "Duplicate column names.")
    for col in REQUIRED_COLUMNS:
        if col not in header:
            f.add("header", f"Missing required column {col!r}.")
    if not any(m in header for m in METRIC_NAMES):
        f.add("header", "No metric columns. Expected some of: " + ", ".join(METRIC_NAMES) + ".")
    if f.count:
        return []
    rows: list[dict[str, Any]] = []
    try:
        for i, cells in enumerate(reader, start=2):
            if not cells or all(not c.strip() for c in cells):
                continue
            if len(rows) >= MAX_ROWS:
                f.add("file", f"More than {MAX_ROWS:,} rows. Split the file.")
                return []
            if len(cells) != len(header):
                f.add(f"row {i}", f"Has {len(cells)} cells but the header has {len(header)}.")
                continue
            rec = dict(zip(header, (c.strip() for c in cells), strict=True))
            metrics: dict[str, Any] = {}
            units: dict[str, str] = {}
            bad = False
            for m in METRIC_NAMES:
                if m in rec:
                    raw = rec[m]
                    if raw == "":
                        metrics[m] = None
                    else:
                        try:
                            metrics[m] = float(raw)
                        except ValueError:
                            f.add(f"row {i}", f"{m}={_short(raw, 30)!r} is not a number.")
                            bad = True
                if rec.get(m + UNIT_SUFFIX):
                    units[m] = rec[m + UNIT_SUFFIX]
            if bad:
                continue
            raw_frame: dict[str, Any] = {
                "timestamp": rec["timestamp"],
                "node_id": rec["node_id"],
                "metrics": metrics,
            }
            for k in OPTIONAL_COLUMNS:
                if rec.get(k):
                    raw_frame[k] = rec[k]
            if units:
                raw_frame["units"] = units
            raw_frame["_where"] = f"row {i}"
            rows.append(raw_frame)
    except csv.Error as exc:
        f.add("file", f"The CSV could not be read: {_short(exc)}")
        return []
    return rows


def parse_json(text: str, f: Findings) -> list[dict[str, Any]]:
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        f.add("file", f"The file is not valid JSON: {_short(exc)}")
        return []
    top_units: dict[str, Any] | None = None
    if isinstance(doc, dict):
        extra = set(doc) - JSON_TOP_KEYS
        if extra:
            f.add("file", f"Unknown top-level keys {sorted(map(_short, extra))[:5]}.")
            return []
        top_units = doc.get("units")
        doc = doc.get("frames")
    if not isinstance(doc, list):
        f.add("file", "Expected a list of frames, or an object with a 'frames' list.")
        return []
    if top_units is not None and not isinstance(top_units, dict):
        f.add("file", "'units' must be an object of metric to unit.")
        return []
    if len(doc) > MAX_ROWS:
        f.add("file", f"More than {MAX_ROWS:,} frames. Split the file.")
        return []
    out: list[dict[str, Any]] = []
    for i, fr in enumerate(doc, start=1):
        if not isinstance(fr, dict):
            f.add(f"frame {i}", "Is not an object.")
            continue
        extra = set(fr) - FRAME_KEYS
        if extra:
            f.add(f"frame {i}", f"Unknown keys {sorted(map(_short, extra))[:5]}.")
            continue
        fr = dict(fr)
        if top_units and "units" not in fr:
            fr["units"] = top_units
        fr["_where"] = f"frame {i}"
        out.append(fr)
    return out


def _check_units(raw: dict[str, Any], where: str, f: Findings) -> bool:
    units = raw.get("units")
    if units is None:
        return True
    if not isinstance(units, dict):
        f.add(where, "units must be an object of metric to unit.")
        return False
    ok = True
    for name, unit in units.items():
        if name not in CANONICAL_UNITS:
            f.add(where, f"units names an unknown metric {_short(name, 30)!r}.")
            ok = False
        elif unit != CANONICAL_UNITS[name]:
            f.add(
                where,
                f"{name} is in {_short(unit, 20)!r}; send {CANONICAL_UNITS[name]!r} "
                "(fractions 0-1, ms, Mbps).",
            )
            ok = False
    return ok


def plural(n: int, word: str) -> str:
    """'1 node', '2 nodes' (thousands separated)."""
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def _summary(frames: list, topology_nodes: int) -> dict[str, Any]:
    counts = {q.value: 0 for q in MetricQuality}
    for fr in frames:
        for m in METRIC_NAMES:
            counts[getattr(fr.metrics, m).quality.value] += 1
    return {"quality_counts": counts, "topology_nodes": topology_nodes}


def _record(row: UploadRow) -> UploadRecord:
    doc = row.document or {}
    first = row.first_timestamp
    last = row.last_timestamp
    return UploadRecord(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        filename=row.filename,
        sha256=row.sha256,
        size_bytes=row.size_bytes,
        uploaded_at=storage.from_db_time(row.uploaded_at),
        rows=row.rows,
        nodes=row.nodes,
        first_timestamp=storage.from_db_time(first) if first else None,
        last_timestamp=storage.from_db_time(last) if last else None,
        source=DataSource.UPLOAD if row.kind == "telemetry" else None,
        quality_counts=doc.get("quality_counts", {}),
    )


def list_uploads(session: Session) -> list[UploadRecord]:
    rows = session.scalars(select(UploadRow).order_by(UploadRow.uploaded_at.desc()).limit(50))
    return [_record(r) for r in rows]


def uploaded_topology(session: Session) -> Topology | None:
    row = session.scalar(
        select(UploadRow)
        .where(UploadRow.kind == "topology")
        .order_by(UploadRow.uploaded_at.desc())
        .limit(1)
    )
    return Topology.model_validate(row.document["topology"]) if row else None


def _reject(f: Findings, message: str) -> UploadResult:
    return UploadResult(
        accepted=False,
        errors=f.items,
        error_count=f.count,
        stored_nothing=True,
        message=message,
    )


def _precheck(filename: str, data: bytes, kinds: tuple[str, ...], f: Findings) -> str | None:
    if len(data) > MAX_BYTES:
        f.add("file", f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
        return None
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in kinds:
        f.add("file", f"Unsupported file type {ext!r}. Use: {', '.join('.' + k for k in kinds)}.")
        return None
    return decode_text(data, f)


def ingest_telemetry(
    session: Session, topology: Topology, filename: str, data: bytes, now: datetime | None = None
) -> UploadResult:
    now = now or utcnow()
    name = sanitize_filename(filename)
    f = Findings()
    text = _precheck(name, data, ("csv", "json"), f)
    if text is None:
        return _reject(f, "The file was rejected and nothing was stored.")
    sha = hashlib.sha256(data).hexdigest()
    if session.scalar(select(UploadRow.id).where(UploadRow.sha256 == sha)):
        f.add("file", "This exact file was already uploaded.")
        return _reject(f, "Duplicate upload. Nothing was stored.")
    raws = parse_csv(text, f) if name.lower().endswith(".csv") else parse_json(text, f)
    if f.count == 0 and not raws:
        f.add("file", "The file has no data rows.")
    frames = []
    seen: set[tuple[str, datetime]] = set()
    for raw in raws:
        where = raw.pop("_where", "row")
        if not _check_units(raw, where, f):
            continue
        if raw.get("source") not in (None, DataSource.UPLOAD.value):
            f.add(where, "source must be 'upload' or left out.")
            continue
        raw = {**raw, "source": DataSource.UPLOAD.value}
        v = validate_raw(raw, topology)
        if v.frame is None:
            f.add(where, _short(v.reason or "invalid frame", 200))
            continue
        key = (v.frame.node_id, v.frame.timestamp)
        if key in seen:
            f.add(where, "Duplicate node and timestamp in this file.")
            continue
        seen.add(key)
        frames.append(v.frame)
    if f.count == 0 and frames:
        stamps = {fr.timestamp for fr in frames}
        existing = storage.existing_identities(session, DataSource.UPLOAD.value, stamps)
        clash = [k for k in seen if k in existing]
        if clash:
            f.add("file", f"{len(clash)} frames already exist from an earlier upload.")
    if f.count:
        return _reject(
            f,
            f"The file was rejected and nothing was stored ({f.count} problem"
            f"{'' if f.count == 1 else 's'}).",
        )
    stamps_sorted = sorted(fr.timestamp for fr in frames)
    row = UploadRow(
        id=f"UPL-{uuid.uuid4().hex[:8]}",
        kind="telemetry",
        filename=name,
        sha256=sha,
        size_bytes=len(data),
        uploaded_at=storage.to_db_time(now),
        rows=len(frames),
        nodes=len({fr.node_id for fr in frames}),
        first_timestamp=storage.to_db_time(stamps_sorted[0]),
        last_timestamp=storage.to_db_time(stamps_sorted[-1]),
        document=_summary(frames, len(topology.nodes)),
    )
    try:
        session.add_all([storage.frame_to_row(fr) for fr in frames])
        session.add(row)
        session.commit()  # frames and the upload record go in together or not at all
    except Exception:
        session.rollback()
        raise
    return UploadResult(
        accepted=True,
        record=_record(row),
        stored_nothing=False,
        message=(
            f"Stored {plural(len(frames), 'frame')} from {plural(row.nodes, 'node')} "
            "as Uploaded data."
        ),
    )


def ingest_topology(
    session: Session, filename: str, data: bytes, now: datetime | None = None
) -> UploadResult:
    now = now or utcnow()
    name = sanitize_filename(filename)
    f = Findings()
    text = _precheck(name, data, ("json",), f)
    if text is None:
        return _reject(f, "The file was rejected and nothing was stored.")
    topo: Topology | None = None
    try:
        doc = json.loads(text)
        if not isinstance(doc, dict):
            f.add("file", "Expected a JSON object with version, slices, nodes and edges.")
        else:
            topo = Topology.model_validate(doc)
            if not 1 <= len(topo.nodes) <= MAX_NODES:
                f.add("nodes", f"A topology needs between 1 and {MAX_NODES} nodes.")
    except (json.JSONDecodeError, RecursionError) as exc:
        f.add("file", f"The file is not valid JSON: {_short(exc)}")
    except ValidationError as exc:
        for e in exc.errors()[:MAX_ERRORS_SHOWN]:
            f.add(".".join(str(p) for p in e["loc"]) or "file", _short(e["msg"], 200))
    if f.count or topo is None:
        return _reject(f, "The topology was rejected and nothing was stored.")
    sha = hashlib.sha256(data).hexdigest()
    row = UploadRow(
        id=f"UPL-{uuid.uuid4().hex[:8]}",
        kind="topology",
        filename=name,
        sha256=sha,
        size_bytes=len(data),
        uploaded_at=storage.to_db_time(now),
        rows=len(topo.edges),
        nodes=len(topo.nodes),
        first_timestamp=None,
        last_timestamp=None,
        document={"topology": topo.model_dump(mode="json")},
    )
    session.add(row)
    session.commit()
    return UploadResult(
        accepted=True,
        record=_record(row),
        stored_nothing=False,
        message=(
            f"Stored a topology with {plural(len(topo.nodes), 'node')} and "
            f"{plural(len(topo.edges), 'edge')}. It "
            "validates telemetry uploads; the live topology is unchanged."
        ),
    )
