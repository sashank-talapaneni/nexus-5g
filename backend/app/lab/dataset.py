"""The labelled lab dataset (data/lab/) as engine input: frames, labels and runs (Stage 9).

A recorded session goes through the same mapping, validation and detection engine as live data.
Splits are whole sessions, fixed in scripts/lab/capture.py before anything was recorded.

Labels (stated, because the real spread of a fault is not known):
  fault active = injected_at < sample time <= ends_at
  node window  1   the injected node while the fault is active (after its first sample)
               -1  excluded: the first active sample; other nodes whose expected intensity
                   (severity x topology factor) is NEGATIVE_S or more while the fault is active
                   (they may or may not show it); and every node for RECOVERY_SAMPLES after it ends
                   (the 10 s rate windows still hold fault traffic)
               0   everything else
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from ..config_loader import ScoringConfig, SlaConfig, Topology
from ..detect.engine import DetectionEngine
from ..detect.evalkit import LOCALISE_AFTER_TICKS, TickRecord
from ..detect.localise import highest_risk_baseline
from ..detect.scoring import ThresholdScorer
from ..ingest.open5gs import map_responses, read_session
from ..ingest.validator import validate_raw
from ..ml.dataset import FAULT_KINDS, NEGATIVE_S, Arrays
from ..schemas.enums import DataSource
from ..schemas.simulation import GroundTruth
from ..schemas.telemetry import TelemetryFrame
from ..topology.graph import DependencyGraph

INTERVAL_S = 5.0
WARM_TICKS = 24  # first sample the engine can score (baseline plus window)
RECOVERY_SAMPLES = 4
SPLITS = ("train", "val", "calibration", "test")
T0 = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class LabSession:
    id: str
    split: str
    truth: GroundTruth | None
    frames: list[list[TelemetryFrame]]  # one list per sample
    active: list[bool]  # fault running at that sample

    @property
    def start(self) -> int | None:
        return self.active.index(True) if True in self.active else None


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_session(path: Path, topology: Topology) -> LabSession:
    info, rows = read_session(path)
    if info.error:
        raise ValueError(f"{path.name}: {info.error}")
    raw = path.read_bytes()
    if path.suffix == ".gz":
        import gzip  # noqa: PLC0415

        raw = gzip.decompress(raw)
    header = json.loads(raw.decode("utf-8-sig").splitlines()[0])
    truth = GroundTruth(**header["ground_truth"]) if header.get("ground_truth") else None
    frames: list[list[TelemetryFrame]] = []
    active: list[bool] = []
    for i, row in enumerate(rows):
        ts = T0 + timedelta(seconds=INTERVAL_S * i)
        raws = map_responses(ts, row["responses"], DataSource.OPEN5GS_RECORDED)
        checked = [validate_raw(f, topology, now=ts + timedelta(days=1)).frame for f in raws]
        frames.append([f for f in checked if f is not None])
        at = _parse(row["t"])
        active.append(bool(truth) and truth.injected_at < at <= truth.ends_at)
    return LabSession(
        id=header.get("session_id", path.stem),
        split=header.get("split", ""),
        truth=truth,
        frames=frames,
        active=active,
    )


def load_split(root: Path, split: str, topology: Topology) -> list[LabSession]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    return [
        load_session(root / s["file"], topology)
        for s in manifest["sessions"]
        if s["split"] == split and (root / s["file"]).is_file()
    ]


def node_label(session: LabSession, node_id: str, tick: int) -> int:
    truth = session.truth
    if truth is None:
        return 0
    start = session.start
    if start is None or tick < start:
        return 0
    if session.active[tick]:
        if node_id == truth.node_id:
            return -1 if tick == start else 1
        factor = next((a.factor for a in truth.affected_nodes if a.node_id == node_id), 0.0)
        return -1 if truth.severity * factor >= NEGATIVE_S else 0
    end = len(session.active) - 1 - session.active[::-1].index(True)
    return -1 if tick - end <= RECOVERY_SAMPLES else 0


def window_arrays(
    sessions: list[LabSession], topology: Topology, cfg: ScoringConfig, graph: DependencyGraph
) -> Arrays:
    """Every (node, tick) window the engine can score, with its baseline and label."""
    node_ids = [n.id for n in topology.nodes]
    rows: list[tuple] = []
    for index, session in enumerate(sessions):
        current = {"t": 0}
        kind = FAULT_KINDS.index(session.truth.fault_type.value) if session.truth else -1

        def hook(node_id, window, baseline, index=index, session=session, kind=kind, at=current):
            t = at["t"]
            rows.append(
                (
                    window.values,
                    baseline.mean,
                    baseline.std,
                    node_label(session, node_id, t),
                    node_ids.index(node_id),
                    index,
                    t,
                    kind,
                )
            )

        engine = DetectionEngine(
            graph,
            cfg,
            interval_s=INTERVAL_S,
            source=DataSource.OPEN5GS_RECORDED,
            window_hook=hook,
        )
        for t, frames in enumerate(session.frames):
            current["t"] = t
            engine.process_tick(frames)
    return Arrays(
        x=np.stack([r[0] for r in rows]).astype(np.float32),
        base_mean=np.stack([r[1] for r in rows]),
        base_std=np.stack([r[2] for r in rows]),
        y=np.array([r[3] for r in rows], dtype=np.int8),
        node=np.array([r[4] for r in rows]),
        scenario=np.array([r[5] for r in rows]),
        tick=np.array([r[6] for r in rows]),
        kind=np.array([r[7] for r in rows]),
    )


@dataclass
class LabRun:
    session: LabSession
    records: list[TickRecord]
    first_alert_tick: int | None  # first tick at or after injection with an active alert
    ranked: list[str] | None
    baseline_ranked: list[str] | None


def run_session(
    session: LabSession,
    cfg: ScoringConfig,
    graph: DependencyGraph,
    *,
    scorer=None,
    sla: SlaConfig | None = None,
) -> LabRun:
    """One method on one session. `sla` given: also the threshold baseline."""
    source = DataSource.OPEN5GS_RECORDED
    engine = DetectionEngine(graph, cfg, interval_s=INTERVAL_S, source=source, scorer=scorer)
    thr = (
        DetectionEngine(
            graph, cfg, interval_s=INTERVAL_S, source=source, scorer=ThresholdScorer(cfg, sla)
        )
        if sla
        else None
    )
    records: list[TickRecord] = []
    first = opened = ranked = base = None
    start = session.start
    ended = False
    for t, frames in enumerate(session.frames):
        res = engine.process_tick(frames)
        thr_res = thr.process_tick(frames) if thr else None
        active = {a.node_id for a in engine.alerts.active_alerts()}
        if start is not None and t >= start:
            if active and first is None:
                first = t
            ended = ended or not session.active[t]
        if opened is None and start is not None and t >= start:
            if any(e.kind == "opened" for e in res.incident_events) or engine.incidents.live():
                opened = t
        if opened is not None and t == opened + LOCALISE_AFTER_TICKS:
            inc = engine.incidents.live() or list(engine.incidents.incidents.values())
            if inc and inc[0].localisation:
                ranked = [c.node_id for c in inc[0].localisation.ranked]
                base = highest_risk_baseline(
                    {n: engine.episodes[n] for n in inc[0].localisation.anomalous_nodes}
                )
        breach = {n: p.score >= 1.0 for n, p in (thr_res.predictions if thr_res else {}).items()}
        records.append(
            TickRecord(
                tick=t,
                positive=session.active[t],
                ignore=ended and not session.active[t],
                max_score=max((p.score for p in res.predictions.values()), default=0.0),
                alert_active=bool(active),
                threshold_breach=any(breach.values()),
            )
        )
    return LabRun(session, records, first, ranked, base)
