import copy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app import storage
from app.config_loader import load_topology
from app.db import make_engine
from app.ingest import IngestionService, SimulationAdapter, validate_raw
from app.runtime import migrate
from app.schemas.enums import FaultType
from app.sim import Simulator, frames_hash
from tests.conftest import metric, valid_frame

TOPO = load_topology()


def ok(raw) -> None:
    r = validate_raw(raw, TOPO)
    assert r.ok, r.reason


def bad(raw, text: str) -> None:
    r = validate_raw(raw, TOPO)
    assert not r.ok
    assert text in (r.reason or ""), r.reason


def test_valid_frame_is_accepted_and_normalised() -> None:
    r = validate_raw(valid_frame(), TOPO)
    assert r.ok and r.frame.node_id == "upf_1"
    assert r.frame.metrics.cpu.value == 0.82 and r.frame.metrics.cpu.quality == "measured"


def test_bare_numbers_are_accepted_as_measured() -> None:
    raw = valid_frame()
    raw["metrics"] = {k: v["value"] for k, v in raw["metrics"].items()}
    r = validate_raw(raw, TOPO)
    assert r.ok and r.frame.metrics.latency_ms.quality == "measured"


def test_missing_metric_becomes_null_with_quality_never_invented() -> None:
    raw = valid_frame()
    del raw["metrics"]["cpu"]
    raw["metrics"]["memory"] = None
    raw["metrics"]["packet_loss"] = {"value": None, "quality": "measured"}
    f = validate_raw(raw, TOPO).frame
    for name in ("cpu", "memory", "packet_loss"):
        m = getattr(f.metrics, name)
        assert m.value is None and m.quality == "unavailable"
    assert f.metrics.latency_ms.value == 23.4


def test_all_metrics_missing_is_rejected() -> None:
    bad(valid_frame(metrics={}), "no usable metrics")


def test_wrong_units_are_rejected_with_a_hint() -> None:
    raw = valid_frame()
    raw["metrics"]["cpu"] = metric(82.0)  # percent instead of fraction
    bad(raw, "outside 0-1")
    raw = valid_frame(units={"latency_ms": "s"})
    bad(raw, "canonical unit is 'ms'")
    ok(valid_frame(units={"latency_ms": "ms", "cpu": "fraction"}))


@pytest.mark.parametrize(
    ("patch", "text"),
    [
        ({"timestamp": "2026-01-01T00:00:00"}, "no timezone"),
        ({"timestamp": "yesterday"}, "not ISO 8601"),
        ({"timestamp": None}, "timestamp is missing"),
        ({"node_id": "upf_9"}, "unknown node_id"),
        ({"node_id": "../etc"}, "unknown node_id"),
        ({"slice_id": "URLLC"}, "does not match topology"),
        ({"node_type": "gnb"}, "does not match topology"),
        ({"source": "carrier_pigeon"}, "unknown source"),
        ({"metrics": "nope"}, "metrics is missing"),
    ],
)
def test_bad_ids_timestamps_and_shapes_are_rejected(patch: dict, text: str) -> None:
    bad(valid_frame(**patch), text)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("12", "not a number"),
        (True, "not a number"),
        (float("nan"), "not finite"),
        (float("inf"), "not finite"),
        (-5.0, "negative"),
    ],
)
def test_non_numeric_and_nonfinite_values_are_rejected(value, text: str) -> None:
    raw = valid_frame()
    raw["metrics"]["latency_ms"] = value
    bad(raw, text)


def test_unknown_metric_and_bad_quality_are_rejected() -> None:
    raw = valid_frame()
    raw["metrics"]["latency_s"] = 0.02
    bad(raw, "unknown metric names")
    raw = valid_frame()
    raw["metrics"]["cpu"] = {"value": 0.5, "quality": "great"}
    bad(raw, "unknown quality")
    raw = valid_frame()
    raw["metrics"]["cpu"] = {"value": 0.5, "quality": "unavailable"}
    bad(raw, "marked unavailable")


def test_future_timestamps_can_be_rejected() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    raw = valid_frame(timestamp="2026-01-01T01:00:00Z")
    assert validate_raw(raw, TOPO, now=now, max_future_s=60).reason.endswith("in the future")
    assert validate_raw(raw, TOPO, now=now).ok


def test_non_dict_frame_is_rejected() -> None:
    bad("hello", "not an object")


# ---- service + storage ------------------------------------------------------------------
@pytest.fixture
def db(tmp_path: Path):
    url = f"sqlite:///{(tmp_path / 'i.sqlite').as_posix()}"
    migrate(url)
    engine = make_engine(url)
    return sessionmaker(engine, expire_on_commit=False)


def test_storage_round_trip_preserves_frames_exactly(db) -> None:
    sim = Simulator(TOPO, seed=42)
    sim.inject(FaultType.CONGESTION, "upf_1", 0.8, 60, start_tick=2)
    frames = [f for _ in range(10) for f in sim.step()]
    with db() as s:
        storage.save_frames(s, frames)
        back, truncated = storage.query_frames(s, limit=5000)
    assert not truncated
    assert frames_hash(back) == frames_hash(frames)
    assert all(f.timestamp.tzinfo is not None for f in back)


def test_ingest_persists_good_frames_and_stores_rejects_with_reason(db) -> None:
    svc = IngestionService(db, TOPO, source="simulation")
    raws = SimulationAdapter(Simulator(TOPO)).poll()
    broken = copy.deepcopy(raws[0])
    broken["metrics"]["cpu"] = 82.0
    res = svc.ingest([*raws[1:], broken, "junk"])
    assert len(res.accepted) == 11 and len(res.rejected) == 2
    with db() as s:
        assert storage.count_frames(s) == 11
        rejects = storage.list_rejects(s)
    assert any("not an object" in r.reason for r in rejects)
    assert any("outside 0-1" in r.reason for r in rejects)
    assert svc.accepted_total == 11 and svc.rejected_total == 2


def test_duplicates_are_rejected_not_stored_twice(db) -> None:
    svc = IngestionService(db, TOPO, source="simulation")
    raws = SimulationAdapter(Simulator(TOPO)).poll()
    assert len(svc.ingest(raws).accepted) == 12
    again = svc.ingest(raws)
    assert again.accepted == [] and len(again.rejected) == 12
    assert "duplicate" in again.rejected[0].reason
    with db() as s:
        assert storage.count_frames(s) == 12
    batch_dupe = svc.ingest(
        [*SimulationAdapter(Simulator(TOPO, start=datetime(2027, 1, 1, tzinfo=UTC))).poll()] * 2
    )
    assert len(batch_dupe.accepted) == 12 and len(batch_dupe.rejected) == 12


def test_query_filters_and_since_semantics(db) -> None:
    svc = IngestionService(db, TOPO, source="simulation")
    sim = Simulator(TOPO)
    adapter = SimulationAdapter(sim)
    for _ in range(6):
        svc.ingest(adapter.poll())
    with db() as s:
        node, _ = storage.query_frames(s, node="upf_1")
        assert len(node) == 6 and {f.node_id for f in node} == {"upf_1"}
        sl, _ = storage.query_frames(s, slice_id="URLLC")
        assert len(sl) == 24
        t2 = node[2].timestamp
        after, _ = storage.query_frames(s, since=t2)
        assert len(after) == 3 * 12 and min(f.timestamp for f in after) > t2
        upto, _ = storage.query_frames(s, until=t2)
        assert len(upto) == 3 * 12
        latest, truncated = storage.query_frames(s, limit=5)
        assert truncated and len(latest) == 5 and latest[-1].timestamp == node[-1].timestamp
        assert len(storage.recent_ticks(s, "simulation", 2)) == 24


def test_a_tick_arriving_during_a_latest_tick_read_is_not_mixed_in(db) -> None:
    svc = IngestionService(db, TOPO, source="simulation")
    adapter = SimulationAdapter(Simulator(TOPO))
    svc.ingest(adapter.poll())
    with db() as s:
        query, calls = s.scalars, []

        def scalars(stmt):
            rows = list(query(stmt))
            if not calls:  # the collector stores the next tick between the two reads
                svc.ingest(adapter.poll())
            calls.append(1)
            return rows

        s.scalars = scalars
        frames = storage.recent_ticks(s, "simulation", 1)
    assert len(frames) == 12 and len({f.node_id for f in frames}) == 12


def test_ground_truth_and_topology_round_trip(db) -> None:
    sim = Simulator(TOPO)
    gt = sim.inject(FaultType.PACKET_LOSS, "gnb_1", 0.5, 60)
    with db() as s:
        saved = storage.save_ground_truth(s, gt)
        assert saved.id is not None
        gt.cleared_at = gt.injected_at
        storage.mark_ground_truth_cleared(s, gt)
        rows = storage.list_ground_truth(s, gt.scenario_id)
        assert rows[0].node_id == "gnb_1" and rows[0].cleared_at is not None
        storage.save_topology(s, TOPO, datetime.now(UTC))
        storage.save_topology(s, TOPO, datetime.now(UTC))  # idempotent
        assert storage.load_stored_topology(s) == TOPO
