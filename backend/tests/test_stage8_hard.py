"""Stage 8: the hard scenario family is separate, reproducible and actually harder to measure."""

import numpy as np

from app.config_loader import load_topology
from app.detect import evalkit as ek
from app.ml import dataset as ds
from app.sim.engine import Simulator, frames_hash
from app.sim.hard import HardProfile, HardSimulator


def run(sim, n=60):
    return [f for _ in range(n) for f in sim.step()]


def test_hard_seeds_are_disjoint_from_every_easy_set_and_from_each_other():
    easy = {s for seeds in ds.SPLIT_SEEDS.values() for s in seeds} | set(ek.DEV_SEEDS)
    hard = [s for seeds in ds.HARD_SPLIT_SEEDS.values() for s in seeds] + ek.HARD_DEV_SEEDS
    assert len(hard) == len(set(hard))
    assert not easy & set(hard)
    assert ds.HARD_SPLIT_SEEDS["test"] == ek.HARD_HELD_OUT_SEEDS


def test_hard_simulator_is_reproducible_and_never_invents_missing_values():
    topo = load_topology()
    profile = HardProfile(noise=3.0, burst_rate=0.1)
    a = run(HardSimulator(topo, profile=profile, seed=5))
    b = run(HardSimulator(topo, profile=profile, seed=5))
    assert frames_hash(a) == frames_hash(b)
    lost = [m for f in a for _, m in f.metrics if m.value is None]
    assert lost and all(m.quality == "unavailable" for m in lost)


def test_neutral_profile_equals_the_easy_simulator():
    topo = load_topology()
    neutral = HardProfile(noise=1.0, drift=0.0, burst_rate=0.0)
    easy = run(Simulator(topo, seed=42))
    assert frames_hash(run(HardSimulator(topo, profile=neutral, seed=42))) == frames_hash(easy)


def test_hard_scenarios_have_slow_onsets_overlaps_and_masking():
    topo = load_topology()
    scen = [s for s in ek.make_hard_scenarios(ek.HARD_DEV_SEEDS, topo) if s.fault]
    assert len(scen) == 60
    overlapping = [s for s in scen if s.extra]
    assert 15 <= len(overlapping) <= 45
    slices = {n.id: n.slice_id for n in topo.nodes}
    for s in overlapping:
        first, second = s.faults
        assert slices[first["node_id"]] != slices[second["node_id"]]
        assert second["start_tick"] < first["start_tick"] + first["duration_ticks"]
    assert sum(f["ramp_up_ticks"] is not None for s in scen for f in s.faults) >= 20
    assert sum(s.fault["downstream_gain"] >= 1.5 for s in scen) >= 30
    assert {s.hard.noise for s in scen} == {2.0, 3.0}


def test_labels_cover_both_overlapping_faults():
    topo = load_topology()
    sc = next(s for s in ek.make_hard_scenarios(ek.HARD_DEV_SEEDS, topo) if s.extra)
    inten = ds.intensities(sc, topo, sc.ticks)
    ids = [n.id for n in topo.nodes]
    for f in sc.faults:
        column = inten[:, ids.index(f["node_id"])]
        assert column[f["start_tick"] + f["duration_ticks"] - 1] >= ds.POSITIVE_S
    assert np.isfinite(inten).all()
