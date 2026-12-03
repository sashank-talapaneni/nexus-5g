"""Stage 10: linear NOTEARS (T83)."""

import warnings

import numpy as np
import pytest

from app.causal import notears
from app.causal.graph import FORBIDDEN, forbidden_indices, load_causal_graph
from app.detect.windows import FEATURES

# known DAG: 0 -> 1 -> 2, 0 -> 3, 3 -> 2
TRUE = np.zeros((4, 4))
TRUE[0, 1], TRUE[1, 2], TRUE[0, 3], TRUE[3, 2] = 1.5, -1.2, 0.9, 1.1


def sample(n: int = 4000, seed: int = 7) -> np.ndarray:
    """Linear SEM with equal noise variance, the case where the DAG is identifiable."""
    noise = np.random.default_rng(seed).standard_normal((n, 4))
    return noise @ np.linalg.inv(np.eye(4) - TRUE)


def test_recovers_a_known_dag():
    w = notears.notears_linear(sample())
    shd = notears.structural_hamming_distance(w, TRUE)
    print(f"SHD to the true graph: {shd}")
    assert shd == 0
    assert np.allclose(w[TRUE != 0], TRUE[TRUE != 0], atol=0.1)


def test_result_is_acyclic():
    x = np.random.default_rng(3).standard_normal((500, 6))
    x[:, 1] += x[:, 0]
    x[:, 0] += 0.8 * x[:, 2]
    x[:, 2] += 0.8 * x[:, 1]  # a feedback loop in the data
    w = notears.notears_linear(x, threshold=0.05)
    assert not notears.has_cycle(w)
    assert notears.acyclicity(w) == pytest.approx(0, abs=1e-6)


def test_masks_are_respected():
    w = notears.notears_linear(sample(), forbidden=[(0, 1), (3, 2)])
    assert w[0, 1] == 0 and w[3, 2] == 0
    assert not np.diag(w).any()


def test_deterministic_for_a_seed():
    x = sample(800)
    a = notears.bootstrap(x, n_boot=10, seed=42)
    b = notears.bootstrap(x, n_boot=10, seed=42)
    assert np.array_equal(a.weights, b.weights)
    assert np.array_equal(a.frequency, b.frequency)


def test_no_warnings_leak():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        notears.notears_linear(notears.standardise(sample(800)))


def test_enforce_dag_drops_the_weakest_edge():
    w = np.zeros((3, 3))
    w[0, 1], w[1, 2], w[2, 0] = 1.0, 0.9, 0.31
    out = notears.enforce_dag(w)
    assert out[2, 0] == 0 and out[0, 1] == 1.0 and out[1, 2] == 0.9


def test_shd_counts_a_reversal_once():
    a, b = np.zeros((3, 3)), np.zeros((3, 3))
    a[0, 1], b[1, 0], b[1, 2] = 1, 1, 1
    assert notears.structural_hamming_distance(a, b) == 2


@pytest.mark.parametrize("data_set", ["simulation", "lab"])
def test_saved_graph_obeys_priors(data_set):
    g = load_causal_graph(data_set)
    assert g.available, g.reason
    assert g.label == "Plausible, not proven causal"
    assert g.acyclic and g.edges
    kept = [(e.cause_metric, e.effect_metric) for e in g.edges]
    assert not set(kept) & set(FORBIDDEN)
    adj = np.zeros((len(FEATURES), len(FEATURES)))
    for a, b in kept:
        adj[FEATURES.index(a), FEATURES.index(b)] = 1
    assert not notears.has_cycle(adj)
    assert all(e.slice_votes >= g.method.min_slice_votes for e in g.edges)
    assert len(forbidden_indices()) == len(g.method.forbidden)


def test_missing_graph_reports_why(tmp_path):
    g = load_causal_graph("simulation", tmp_path)
    assert not g.available and "build_causal_graph" in g.reason
    assert g.edges == []


def test_api_explanation_and_context_use_the_notears_graph(client):
    body = client.get("/api/causal-graph").json()
    assert body["available"] and body["data_set"] == "simulation"
    kept = {(e["cause_metric"], e["effect_metric"]) for e in body["edges"]}
    assert client.post("/api/sim/step", json={"steps": 40}).status_code == 200
    r = client.post(
        "/api/sim/inject",
        json={"fault_type": "congestion", "node_id": "upf_1", "severity": 0.8, "duration_s": 300},
    )
    assert r.status_code == 200, r.text
    assert client.post("/api/sim/step", json={"steps": 30}).status_code == 200
    inc = client.get("/api/incidents").json()["incidents"][0]
    rel = inc["graph_context"]["metric_relationships"]
    assert rel and {(x["cause_metric"], x["effect_metric"]) for x in rel} <= kept
    assert all(x["weight"] is not None and x["stability"] is not None for x in rel)
    e = client.get(f"/api/incidents/{inc['id']}/explanation").json()
    assert {(x["cause_metric"], x["effect_metric"]) for x in e["relevant_edges"]} <= kept
