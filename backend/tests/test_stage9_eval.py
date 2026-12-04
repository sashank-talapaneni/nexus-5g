"""Stage 9: the lab labelling rule and the lab-beside-simulation report (no WSL needed)."""

import json

from app.config_loader import load_scoring, load_topology
from app.lab.dataset import (
    RECOVERY_SAMPLES,
    WARM_TICKS,
    load_session,
    node_label,
    run_session,
    window_arrays,
)
from app.lab.report import lab_cells, with_lab
from app.schemas.bench import BenchmarkTarget
from app.settings import REPO_ROOT
from app.topology.graph import DependencyGraph

FIXTURE = REPO_ROOT / "fixtures" / "open5gs_session.jsonl"
topo = load_topology()


def session():
    return load_session(FIXTURE, topo)


def test_real_capture_loads_with_its_ground_truth():
    s = session()
    assert s.truth.node_id == "upf_1"
    assert len(s.frames) == 56 and all(len(f) == 12 for f in s.frames)
    assert s.start == 32 and 15 <= sum(s.active) <= 19


def test_labels_only_the_injected_node_positive_and_exclude_the_uncertain():
    s = session()
    end = len(s.active) - 1 - s.active[::-1].index(True)
    assert node_label(s, "upf_1", s.start - 1) == 0
    assert node_label(s, "upf_1", s.start) == -1  # the rate window is still mostly healthy
    assert node_label(s, "upf_1", s.start + 3) == 1
    assert node_label(s, "app_1", s.start + 3) == -1  # may or may not show it
    assert node_label(s, "gnb_3", s.start + 3) == 0
    assert node_label(s, "upf_1", end + RECOVERY_SAMPLES) == -1
    assert node_label(s, "upf_1", end + RECOVERY_SAMPLES + 1) == 0


def test_windows_and_a_run_through_the_real_engine():
    s = session()
    cfg, graph = load_scoring(), DependencyGraph(topo)
    a = window_arrays([s], topo, cfg, graph)
    assert a.x.shape[1:] == (12, 6) and int(a.tick.min()) == WARM_TICKS
    assert set(a.y.tolist()) == {-1, 0, 1}
    run = run_session(s, cfg, graph)  # heuristic: deterministic, no model file needed
    assert not any(r.alert_active for r in run.records[: s.start])
    assert run.first_alert_tick is not None and run.ranked[0] == "upf_1"


def _method(f1: float, top1: float, cause: int) -> dict:
    return {
        "tick": {"f1": f1, "roc_auc": 0.96, "fpr": 0.02, "fault_to_alert_median_s": 5.0},
        "localisation": {"method_top1": top1, "method_top3": 1.0, "highest_risk_top1": 0.5},
        "diagnosis": {
            "n": 10,
            "cause_correct": cause,
            "action_valid": cause,
            "injection_to_audit_p95_s": 30.0,
        },
    }


LAB = {
    "live_method": "sim_gru",
    "methods": {
        "sim_gru": {
            **_method(0.7, 0.9, 6),
            "window": {"coverage": {"coverage": 0.95, "calibration_windows": 1200}},
        },
        "heuristic": _method(0.75, 0.4, 5),
        "threshold": _method(0.6, 0.4, 5),
    },
}


def test_simulator_calibration_is_not_called_calibrated_on_lab_data(tmp_path):
    from app.ml.scorer import load_model_status
    from app.runtime import _uncalibrated_here

    sim = load_model_status()
    here = _uncalibrated_here(sim)
    assert sim.calibration.status.value == "calibrated"
    assert here.calibration.status.value == "stale" and here.loaded is sim.loaded
    assert "simulator" in here.calibration.stale_reason


def test_state_survives_a_source_switch_in_progress():
    """Found by e2e:demo: /api/state during a switch raised on a simulator that had just gone."""
    from app.runtime import Runtime
    from app.schemas.enums import DataSource

    class SwitchWins:
        """Entering the lock is where the switch (which held it) has just removed the simulator."""

        def __enter__(self):
            rt.simulator = None

        def __exit__(self, *_):
            return False

    rt = Runtime.__new__(Runtime)
    rt.source, rt.simulator, rt.lock = DataSource.SIMULATION, object(), SwitchWins()
    assert rt.active_faults() == []


def test_lab_cells_use_the_same_pass_marks_and_report_misses():
    cells = lab_cells(LAB)
    assert cells["F1, temporal GRU"] == ("0.700", False)
    assert cells["GRU vs best baseline"] == ("-0.050", False)
    assert cells["Localisation beats"][1] is True
    assert cells["Localisation Top-1 / Top-3"][0].startswith("0.90 / ")
    assert cells["Correct cause"] == ("6/10", False)
    assert cells["Empirical coverage"] == ("95.0%", False)
    assert cells["Injection to audit"] == ("30 s", False)


def test_lab_value_sits_beside_the_simulation_value():
    def target(metric):
        return BenchmarkTarget(
            area="x", metric=metric, value="sim", target="t", status="pass", evidence="e"
        )

    out = with_lab([target("F1, temporal GRU"), target("UI update after a new frame")], LAB)
    assert (out[0].value, out[0].lab_value, out[0].lab_status) == ("sim", "0.700", "fail")
    assert out[1].lab_value is None and out[1].lab_status == "not_measured"


def test_capture_rejects_a_session_whose_slice_carries_no_user_data():
    """Registration and probes can look fine while the radio link is dead (seen after a sleep)."""
    import gzip
    import sys

    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lab"))
    import capture

    path = REPO_ROOT / "fixtures" / "open5gs_session.jsonl"
    text = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    rows = [json.loads(x) for x in text.decode("utf-8").splitlines()[1:31]]
    assert capture.silent_upfs(rows) == []
    for row in rows:
        for series in row["responses"]["throughput_mbps"]["data"]["result"]:
            if series["metric"]["node"] == "upf_2":
                series["value"][1] = "0"
    assert capture.silent_upfs(rows) == ["upf_2"]
