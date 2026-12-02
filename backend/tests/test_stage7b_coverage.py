"""Stage 7b: tests for the evaluation kit, dataset builder, checkpoint loader and auxiliary forest.

These close real coverage gaps: they check behaviour (labels, splits, hash checks).
"""

import json
import shutil

import numpy as np
import pytest

from app.config_loader import load_sla
from app.detect import evalkit as ek
from app.ml import aux_rf, dataset
from app.ml.artifacts import ModelUnavailable, load_artifacts, sha256_file
from tests.helpers import GRAPH, SCORING, TOPOLOGY


# ---- evaluation kit -------------------------------------------------------------------------
def test_auc_known_values_and_ties():
    assert ek.auc([0.1, 0.2, 0.8, 0.9], [False, False, True, True]) == 1.0
    assert ek.auc([0.9, 0.8, 0.2, 0.1], [False, False, True, True]) == 0.0
    assert ek.auc([0.5, 0.5, 0.5, 0.5], [False, True, False, True]) == 0.5
    assert np.isnan(ek.auc([0.1, 0.2], [True, True]))


def test_prf_handles_zero_denominators():
    assert ek.prf(8, 2, 2) == pytest.approx((0.8, 0.8, 0.8))
    assert ek.prf(0, 0, 0) == (0.0, 0.0, 0.0)
    assert ek.prf(0, 3, 4) == (0.0, 0.0, 0.0)


def test_make_scenarios_is_deterministic_and_covers_every_pair():
    a = ek.make_scenarios([9001], TOPOLOGY, healthy_per_seed=2)
    b = ek.make_scenarios([9001], TOPOLOGY, healthy_per_seed=2)
    assert [s.fault for s in a] == [s.fault for s in b]
    faults = [s for s in a if s.fault]
    assert len(faults) == 5 * len(TOPOLOGY.nodes)
    assert len({(s.fault["fault_type"], s.fault["node_id"]) for s in faults}) == len(faults)
    assert sum(1 for s in a if s.fault is None) == 2
    assert len({s.seed for s in a}) == len(a)  # no two scenarios share a simulator seed


def test_run_scenario_alerts_after_the_fault_not_before():
    sc = next(
        s
        for s in ek.make_scenarios([9001], TOPOLOGY, healthy_per_seed=0)
        if s.name == "congestion@upf_1"
    )
    res = ek.run_scenario(sc, TOPOLOGY, SCORING, load_sla(), GRAPH)
    assert res.ground_truth is not None and res.ground_truth.node_id == "upf_1"
    start = sc.fault["start_tick"]
    assert res.first_alert_tick is not None and res.first_alert_tick >= start
    assert not any(r.alert_active for r in res.records[:start])
    assert res.ranked and res.ranked[0] == "upf_1"
    assert any(r.positive for r in res.records) and any(r.ignore for r in res.records)


def test_run_scenario_healthy_never_alerts():
    sc = ek.make_scenarios([9001], TOPOLOGY, healthy_per_seed=1)[-1]
    assert sc.fault is None
    res = ek.run_scenario(sc, TOPOLOGY, SCORING, load_sla(), GRAPH, with_threshold=False)
    assert res.ground_truth is None and res.first_alert_tick is None
    assert not any(r.alert_active for r in res.records)


# ---- dataset builder ------------------------------------------------------------------------
def test_label_window_has_a_dead_band():
    assert dataset.label_window(np.array([0.0, 0.0, 0.5])) == 1
    assert dataset.label_window(np.array([0.9, 0.9, 0.01])) == 0
    assert dataset.label_window(np.array([0.0, 0.0, 0.10])) == -1  # between the two limits: ignored


def test_splits_use_disjoint_seeds_and_test_is_the_held_out_set():
    seen: set[int] = set()
    for name, seeds in dataset.SPLIT_SEEDS.items():
        assert not (seen & set(seeds)), f"{name} shares a seed with an earlier split"
        seen |= set(seeds)
    assert dataset.SPLIT_SEEDS["test"] == ek.HELD_OUT_SEEDS
    assert not (set(dataset.SPLIT_SEEDS["train"]) & set(ek.HELD_OUT_SEEDS))


def test_intensities_are_zero_for_healthy_and_peak_at_the_fault_node():
    healthy = ek.EvalScenario("healthy#0", 1, 60, None)
    assert dataset.intensities(healthy, TOPOLOGY, 60).sum() == 0
    sc = next(
        s
        for s in ek.make_scenarios([101], TOPOLOGY, healthy_per_seed=0)
        if s.name == "cpu_overload@app_1"
    )
    inten = dataset.intensities(sc, TOPOLOGY, sc.ticks)
    ids = [n.id for n in TOPOLOGY.nodes]
    j = ids.index("app_1")
    assert inten[: sc.fault["start_tick"]].sum() == 0
    assert inten[:, j].max() == pytest.approx(inten.max())
    assert inten[:, j].max() > dataset.POSITIVE_S


def test_generate_scenario_shapes_labels_and_arrays_roundtrip(tmp_path):
    sc = next(
        s
        for s in ek.make_scenarios([101], TOPOLOGY, healthy_per_seed=0)
        if s.name == "congestion@gnb_1"
    )
    arr = dataset.generate_scenario(sc, TOPOLOGY, SCORING, GRAPH, scenario_index=7, stride=4)
    n = len(arr.y)
    assert n > 0 and arr.x.shape == (n, 12, 6) and arr.base_std.shape == (n, 6)
    assert set(np.unique(arr.y)) <= {-1, 0, 1} and (arr.y == 1).any() and (arr.y == 0).any()
    assert (arr.scenario == 7).all() and (arr.kind == dataset.FAULT_KINDS.index("congestion")).all()
    assert (arr.tick % 4 == 0).all()  # stride keeps every fourth tick only
    assert (arr.usable().y >= 0).all() and len(arr.usable().y) < n + 1
    path = tmp_path / "a.npz"
    arr.save(path)
    back = dataset.Arrays.load(path)
    assert np.array_equal(back.y, arr.y) and np.array_equal(back.x, arr.x)
    both = dataset.Arrays.concat([arr, back])
    assert len(both.y) == 2 * n


def test_generate_split_in_process_matches_scenario_list():
    # smallest split, one process: every scenario contributes windows, both classes appear
    arr, scenarios = dataset.generate_split("val", stride=24, workers=1)
    assert len(scenarios) == len(
        ek.make_scenarios(dataset.SPLIT_SEEDS["val"], TOPOLOGY, healthy_per_seed=3)
    )
    assert set(np.unique(arr.scenario)) == set(range(len(scenarios)))
    assert (arr.y == 1).any() and (arr.y == 0).any()


# ---- checkpoint loading ---------------------------------------------------------------------
def test_load_artifacts_rejects_each_kind_of_damage(tmp_path):
    from app.ml.artifacts import DEFAULT_MODEL_DIR

    src = DEFAULT_MODEL_DIR
    good = tmp_path / "good"
    shutil.copytree(src, good)
    assert load_artifacts(good).sha256 == sha256_file(good / "model.pt")

    def broken(name: str, mutate) -> str:
        d = tmp_path / name
        shutil.copytree(src, d)
        mutate(d)
        with pytest.raises(ModelUnavailable) as e:
            load_artifacts(d)
        return str(e.value)

    def meta_edit(**changes):
        def go(d):
            p = d / "metadata.json"
            m = json.loads(p.read_text())
            m.update(changes)
            p.write_text(json.dumps(m))

        return go

    assert "unreadable" in broken("badmeta", lambda d: (d / "metadata.json").write_text("{nope"))
    assert "scaler hash" in broken(
        "scaler", lambda d: (d / "scaler.json").write_text((d / "scaler.json").read_text() + " ")
    )
    assert "feature order" in broken("feat", meta_edit(feature_order=["x"]))
    assert "window length" in broken("win", meta_edit(window_length=7))
    assert "hash" in broken("sha", meta_edit(checkpoint_sha256="0" * 64))
    assert "missing" in broken("gone", lambda d: (d / "scaler.json").unlink())


def test_calibration_file_that_is_garbage_means_unavailable_not_a_crash(tmp_path):
    from app.ml.artifacts import DEFAULT_MODEL_DIR

    d = tmp_path / "m"
    shutil.copytree(DEFAULT_MODEL_DIR, d)
    (d / "calibration.json").write_text("{}")
    assert load_artifacts(d).calibration is None  # scores are still produced, interval unavailable


# ---- auxiliary forest -----------------------------------------------------------------------
def test_summary_features_slope_and_nan_handling():
    vals = np.tile(np.arange(12, dtype=float)[:, None], (1, 6))
    f = aux_rf.summary_features(vals, np.zeros(6), np.ones(6))
    assert f.shape == (18,) == (len(aux_rf.FEATURE_NAMES),)
    assert f[0] == 11.0 and f[2] == pytest.approx(1.0)  # last z and slope of cpu
    flat = aux_rf.summary_features(np.ones((12, 6)), np.ones(6), np.zeros(6))  # zero std
    assert np.isfinite(flat).all()


def test_aux_forest_hash_check_and_label(tmp_path):
    rng = np.random.default_rng(0)
    x = rng.normal(size=(200, 18))
    y = (x[:, 0] > 0).astype(int)
    rf = aux_rf.train_rf(x, y)
    digest = aux_rf.save_rf(rf, tmp_path)
    ok = aux_rf.AuxExplainer(tmp_path, digest)
    assert ok.rf is not None
    with pytest.raises(ModelUnavailable):
        aux_rf.AuxExplainer(tmp_path, "0" * 64)
    with pytest.raises(ModelUnavailable):
        aux_rf.AuxExplainer(tmp_path, None)
    with pytest.raises(ModelUnavailable):
        aux_rf.AuxExplainer(tmp_path / "empty", digest)
    assert "not the GRU" in aux_rf.LABEL
