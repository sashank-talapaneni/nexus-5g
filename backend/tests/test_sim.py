import pytest

from app.config_loader import load_topology
from app.schemas.enums import FaultType
from app.sim import Simulator, frames_hash
from app.sim.scenarios import load_all, load_by_name, run_scenario

TOPO = load_topology()


def run(sim: Simulator, n: int) -> list[list]:
    return [sim.step() for _ in range(n)]


def val(frames, node: str, metric: str) -> float:
    f = next(f for f in frames if f.node_id == node)
    return getattr(f.metrics, metric).value


def flat(ticks):
    return [f for t in ticks for f in t]


def test_same_seed_gives_identical_frames_by_hash() -> None:
    a = flat(run(Simulator(TOPO, seed=42), 120))
    b = flat(run(Simulator(TOPO, seed=42), 120))
    assert len(a) == 120 * 12
    assert frames_hash(a) == frames_hash(b)


def test_different_seed_differs() -> None:
    a = flat(run(Simulator(TOPO, seed=42), 30))
    b = flat(run(Simulator(TOPO, seed=43), 30))
    assert frames_hash(a) != frames_hash(b)


def test_same_seed_same_injection_is_identical() -> None:
    def go():
        s = Simulator(TOPO, seed=7)
        s.inject(FaultType.CONGESTION, "upf_1", 0.8, 100, start_tick=10)
        return frames_hash(flat(run(s, 60)))

    assert go() == go()


def test_baseline_is_complete_in_range_and_varies() -> None:
    frames = flat(run(Simulator(TOPO), 100))
    assert {f.node_id for f in frames} == {n.id for n in TOPO.nodes}
    assert {f.slice_id for f in frames} == {"eMBB", "URLLC", "mMTC"}
    assert all(f.source.value == "simulation" and f.fault_label is False for f in frames)
    cpu = [f.metrics.cpu.value for f in frames if f.node_id == "upf_1"]
    assert all(0 <= c <= 1 for c in cpu)
    assert max(cpu) - min(cpu) > 0.02  # controlled variation, not a constant
    assert all(m.quality == "measured" for f in frames for m in vars(f.metrics).values())


def test_clock_is_simulated_and_five_seconds_apart() -> None:
    ticks = run(Simulator(TOPO), 3)
    ts = [t[0].timestamp for t in ticks]
    assert (ts[1] - ts[0]).total_seconds() == 5
    assert ts[0].isoformat() == "2026-01-01T00:00:00+00:00"


# metric -> expected direction at the source during the hold period
DIRECTIONS = {
    FaultType.CONGESTION: {
        "prb_utilization": 1,
        "latency_ms": 1,
        "packet_loss": 1,
        "throughput_mbps": -1,
        "cpu": 1,
    },
    FaultType.CPU_OVERLOAD: {"cpu": 1, "memory": 1, "latency_ms": 1, "throughput_mbps": -1},
    FaultType.PACKET_LOSS: {"packet_loss": 1, "throughput_mbps": -1, "latency_ms": 1},
    FaultType.VNF_DEGRADATION: {
        "memory": 1,
        "cpu": 1,
        "latency_ms": 1,
        "throughput_mbps": -1,
        "packet_loss": 1,
    },
    FaultType.LATENCY_SPIKE: {"latency_ms": 1, "throughput_mbps": -1},
}


@pytest.mark.parametrize("kind", list(FaultType))
def test_each_fault_changes_the_right_metrics_in_the_right_direction(kind) -> None:
    node = "upf_1"
    base = run(Simulator(TOPO, seed=42), 40)
    sim = Simulator(TOPO, seed=42)
    sim.inject(kind, node, 0.8, 100, start_tick=10)
    faulted = run(sim, 40)
    tick = 25  # well inside the hold period
    for metric, direction in DIRECTIONS[kind].items():
        delta = val(faulted[tick], node, metric) - val(base[tick], node, metric)
        assert delta * direction > 0, f"{kind}: {metric} moved the wrong way ({delta})"
    # metrics the fault does not touch stay exactly at baseline
    untouched = set(vars(base[0][0].metrics)) - set(DIRECTIONS[kind])
    for metric in untouched:
        assert val(faulted[tick], node, metric) == val(base[tick], node, metric)


def test_severity_scales_the_effect() -> None:
    def lat(sev: float) -> float:
        s = Simulator(TOPO, seed=42)
        s.inject(FaultType.CONGESTION, "upf_1", sev, 100, start_tick=0)
        return val(run(s, 20)[15], "upf_1", "latency_ms")

    assert lat(0.2) < lat(0.5) < lat(0.9)


def test_fault_ends_after_duration() -> None:
    sim = Simulator(TOPO, seed=42)
    sim.inject(FaultType.CONGESTION, "upf_1", 0.9, 50, start_tick=5)  # 10 ticks
    base = run(Simulator(TOPO, seed=42), 40)
    ticks = run(sim, 40)
    assert val(ticks[12], "upf_1", "latency_ms") > 2 * val(base[12], "upf_1", "latency_ms")
    assert val(ticks[30], "upf_1", "latency_ms") == val(base[30], "upf_1", "latency_ms")


def test_fault_propagates_to_neighbours_with_attenuation_and_delay() -> None:
    node = "upf_1"
    base = run(Simulator(TOPO, seed=42), 40)
    sim = Simulator(TOPO, seed=42)
    gt = sim.inject(FaultType.CONGESTION, node, 0.9, 150, start_tick=10)
    ticks = run(sim, 40)
    hops = {a.node_id: a.hops for a in gt.affected_nodes}
    assert hops["router_1"] == 1 and hops["app_1"] == 1 and hops["router_2"] == 2

    def lift(n: str, t: int) -> float:
        return val(ticks[t], n, "latency_ms") / val(base[t], n, "latency_ms")

    # delay: neighbours are untouched on the injection tick, then show symptoms
    assert lift("app_1", 10) == pytest.approx(1.0)
    assert lift("app_1", 25) > 1.3
    assert lift("router_1", 25) > 1.1
    # attenuation: the source is hit hardest, further nodes less
    assert lift(node, 25) > lift("app_1", 25) > lift("router_2", 25) >= 1.0
    # neighbours show symptoms only (no CPU change); a node three hops away is touched least
    assert val(ticks[25], "app_1", "cpu") == val(base[25], "app_1", "cpu")
    assert 1.0 <= lift("upf_3", 25) < lift("router_2", 25)


def test_labels_mark_only_the_initiating_node() -> None:
    sim = Simulator(TOPO, seed=42)
    sim.inject(FaultType.CONGESTION, "upf_1", 0.9, 50, start_tick=5)
    ticks = run(sim, 30)
    for i, tick in enumerate(ticks):
        labelled = {f.node_id for f in tick if f.fault_label}
        assert labelled == ({"upf_1"} if 5 <= i < 15 else set())
    f = next(f for f in ticks[8] if f.node_id == "upf_1")
    assert f.fault_type == FaultType.CONGESTION
    assert f.scenario_id == "SCN-manual_congestion-42"


def test_ground_truth_is_recorded_with_the_run() -> None:
    sim = Simulator(TOPO, seed=42)
    gt = sim.inject(FaultType.LATENCY_SPIKE, "router_2", 0.5, 60, start_tick=4)
    assert gt.node_id == "router_2" and gt.fault_type == FaultType.LATENCY_SPIKE
    assert gt.injected_at.isoformat() == "2026-01-01T00:00:20+00:00"
    assert gt.scenario_id == "SCN-manual_latency_spike-42" and gt.seed == 42
    assert sim.ground_truths == [gt]


def test_shared_router_fault_reaches_all_slices() -> None:
    sim = Simulator(TOPO, seed=42)
    gt = sim.inject(FaultType.CONGESTION, "router_1", 0.9, 150, start_tick=5)
    slices = {next(n.slice_id for n in TOPO.nodes if n.id == a.node_id) for a in gt.affected_nodes}
    assert slices == {"eMBB", "URLLC", "mMTC"}
    base = run(Simulator(TOPO, seed=42), 30)
    ticks = run(sim, 30)
    for n in ("upf_2", "upf_3", "router_2", "router_3"):
        assert val(ticks[20], n, "latency_ms") > val(base[20], n, "latency_ms")


def test_downstream_node_can_look_worse_than_the_true_source() -> None:
    scn = load_by_name("downstream_masked")
    base_ticks, _ = run_scenario(load_by_name("normal"), TOPO)
    ticks, gts = run_scenario(scn, TOPO)
    assert gts[0].node_id == "upf_1"
    t = 55

    def lift(n: str) -> float:
        return val(ticks[t], n, "latency_ms") / val(base_ticks[t], n, "latency_ms")

    assert lift("app_1") > lift("upf_1") > 1.2


def test_unknown_node_is_rejected() -> None:
    with pytest.raises(ValueError):
        Simulator(TOPO).inject(FaultType.CONGESTION, "upf_9", 0.5, 30)


def test_clear_stops_faults_and_marks_ground_truth() -> None:
    sim = Simulator(TOPO, seed=42)
    sim.inject(FaultType.CONGESTION, "upf_1", 0.9, 500, start_tick=0)
    run(sim, 10)
    assert len(sim.active_faults()) == 1
    cleared = sim.clear()
    assert len(cleared) == 1 and cleared[0].cleared_at is not None
    assert sim.active_faults() == []
    assert not any(f.fault_label for f in sim.step())


# ---- scenarios --------------------------------------------------------------------------
def test_at_least_twelve_scenarios_with_required_coverage() -> None:
    scns = load_all()
    assert len(scns) >= 12
    kinds: dict[str, int] = {}
    for s in scns:
        assert s.scenario_id == f"SCN-{s.name}-{s.seed}"
        assert "expected" in s.model_fields_set
        for f in s.faults:
            kinds[f.fault_type.value] = kinds.get(f.fault_type.value, 0) + 1
    assert all(kinds.get(k.value, 0) >= 2 for k in FaultType)
    assert any(not s.faults for s in scns)  # normal
    shared = load_by_name("shared_router_fault")
    assert shared.faults[0].node_id.startswith("router")


ALL_NAMES = [s.name for s in load_all()]


@pytest.mark.parametrize("name", ALL_NAMES)
def test_every_scenario_replays_exactly(name: str) -> None:
    scn = load_by_name(name)
    a, gt_a = run_scenario(scn, TOPO)
    b, gt_b = run_scenario(scn, TOPO)
    assert len(a) == scn.ticks
    assert frames_hash(flat(a)) == frames_hash(flat(b))
    assert [g.model_dump() for g in gt_a] == [g.model_dump() for g in gt_b]
    assert all(f.scenario_id == scn.scenario_id for f in a[0])
    labelled = [f for f in flat(a) if f.fault_label]
    assert bool(labelled) == bool(scn.faults)
