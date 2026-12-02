"""Benchmarks as tests: safety table and diagnosis rubric run in CI, and the rubric can fail."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.bench import diagnosis as diag_bench
from app.bench import safety as safety_bench
from app.config_loader import load_topology
from app.diagnosis.providers import OfflineProvider
from tests.helpers3 import CATALOGUE

RESULTS = Path(__file__).resolve().parents[2] / "results" / "benchmarks.json"


def test_safety_benchmark_meets_the_part4_mark():
    r = safety_bench.run()
    assert r["passed"], [c for c in r["cases"] if not c["correct"]]
    assert r["min_violations_per_constraint"] >= 4 and r["valid_cases"] >= 8
    assert r["valid_cases_accepted"] == r["valid_cases"], "the gate must not reject valid cases"
    assert set(r["per_constraint"]) == set(safety_bench.CONSTRAINTS)


def test_safety_benchmark_would_catch_a_gate_that_rejects_everything():
    from app.diagnosis import safety as gate_module

    real = gate_module.SafetyGate.evaluate

    def paranoid(self, *a, **k):
        res = real(self, *a, **k)
        res.failed_checks = [*res.failed_checks, "Confidence"]
        return res

    gate_module.SafetyGate.evaluate = paranoid
    try:
        assert safety_bench.run()["passed"] is False
    finally:
        gate_module.SafetyGate.evaluate = real


def test_diagnosis_cases_are_balanced_and_deterministic():
    nodes = [n.id for n in load_topology().nodes]
    cases = diag_bench.make_cases(nodes)
    assert len(cases) == 30 and cases == diag_bench.make_cases(nodes)
    for kind in {c.fault for c in cases}:
        mine = [c for c in cases if c.fault == kind]
        assert len(mine) == 6 and len({c.node for c in mine}) == 6
    assert min(c.seed for c in cases) >= 9101  # never a development seed


class WrongProvider(OfflineProvider):
    """Always claims a latency spike on the right node: a lazy answer the rubric must punish."""

    def diagnose(self, ctx):
        out = super().diagnose(ctx)
        out.update(
            fault_type="latency_spike",
            recommended_action="low_latency_route",
            risk_classification="low",
            supporting_evidence=["Something looks slow|Telemetry"],
        )
        return out


def test_rubric_can_fail_and_scores_a_lazy_answer_low():
    nodes = [n.id for n in load_topology().nodes]
    cases = diag_bench.make_cases(nodes)[:12]  # congestion and cpu_overload cases
    r = diag_bench.run(provider=WrongProvider(CATALOGUE), cases=cases)
    assert r["rubric_pass_rate"] < 0.5 and r["cause_accuracy"] < 0.5


def test_offline_diagnosis_benchmark_on_held_out_incidents():
    r = diag_bench.run()
    assert r["n"] == 30 and r["diagnosed"] == 30
    assert r["cause_accuracy"] >= 0.80, r["by_fault"]
    assert r["action_allowed_rate"] == 1.0
    assert r["provider"] == "Offline rules"


def test_benchmarks_endpoint_serves_the_stored_results(client: TestClient):
    body = client.get("/api/benchmarks").json()
    if not RESULTS.exists():
        assert body["available"] is False and "run_benchmarks" in body["note"]
        return
    assert body["available"] and len(body["targets"]) >= 15
    assert all(t["status"] in {"pass", "fail", "not_measured"} for t in body["targets"])
    raw = json.loads(RESULTS.read_text(encoding="utf-8"))
    assert [t["metric"] for t in body["targets"]] == [t["metric"] for t in raw["targets"]]
